from django.db import models
from django.core.validators import RegexValidator
from django.utils import timezone
from django.contrib.auth.models import Group, User
from django.urls import reverse
from django.core.exceptions import ValidationError
from datetime import date
from django.db.models import Q
from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver

class ConducteurActiveManager(models.Manager):
    """Manager pour récupérer uniquement les conducteurs actifs"""
    def get_queryset(self):
        aujourd_hui = date.today()
        # Conducteurs sans date de sortie OU avec date de sortie future
        condition_date = Q(date_sortie__isnull=True) | Q(date_sortie__gt=aujourd_hui)
        
        return super().get_queryset().filter(
            actif_p=True
        ).filter(condition_date)

class NotationRecentManager(models.Manager):
    """Manager pour les notations récentes (6 derniers mois)"""
    def get_queryset(self):
        from datetime import datetime, timedelta
        six_months_ago = date.today() - timedelta(days=180)
        return super().get_queryset().filter(date_notation__gte=six_months_ago)


class Societe(models.Model):
    nom = models.CharField(max_length=255, help_text="Nom de la société")
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    
    def __str__(self):
        return self.nom

    def clean(self):
        if self.nom:
            self.nom = self.nom.strip()
        if not self.nom:
            raise ValidationError({'nom':"Un nom de société est requis."})

    class Meta:
        verbose_name = "Société"
        verbose_name_plural = "Sociétés"
        ordering = ['nom']
        indexes = [models.Index(fields=['nom']),]

class Service(models.Model):
    nom = models.CharField(max_length=255, help_text="Nom du service")
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    
    def __str__(self):
        return self.nom

    def clean(self):
        if self.nom:
            self.nom = self.nom.strip()
        if not self.nom:
            raise ValidationError({'nom': "Un nom de service est requis."})

    class Meta:
        verbose_name = "Service"
        verbose_name_plural = "Services"
        ordering = ['nom']
        indexes = [models.Index(fields=['nom']),]
    
class Site(models.Model):
    nom = models.CharField(max_length=255, help_text="Commune du site")
    code_postal = models.CharField(
        max_length=5,
        validators=[RegexValidator(r'^\d{5}$', message='Un code postal français contient 5 caractères')],
        help_text="Code postal français sur 5 caractères."
    )
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    def __str__(self):
        return f"{self.nom} ({self.code_postal})"

    def clean(self):
        if self.nom:
            self.nom = self.nom.strip()
        if not self.nom:
            raise ValidationError({'nom':"Un nom de commune est requis."})

    class Meta:
        verbose_name = "Site"
        verbose_name_plural = "Sites"
        ordering = ['code_postal','nom']
        unique_together = ['code_postal','nom']
        indexes = [
            models.Index(fields=['code_postal']),
            models.Index(fields=['nom']),
        ]

class Conducteur(models.Model):
    erp_id = models.IntegerField(unique=True, help_text="Identifiant du conducteur dans l'ERP.")
    nom = models.CharField(max_length=255)
    prenom = models.CharField(max_length=255)
    nom_slug = models.CharField(max_length=255, blank=True, help_text="Nom original pour l'affichage")
    prenom_slug = models.CharField(max_length=255, blank=True, help_text="Prénom original pour l'affichage")    
    date_naissance = models.DateField(null=True, blank=True, help_text="Date de naissance (optionnelle).")
    date_entree = models.DateField(help_text="Date d'embauche")
    date_sortie = models.DateField(null=True, blank=True, help_text="Date de fin de contrat.")
    service = models.ForeignKey(Service, on_delete=models.CASCADE, help_text="Nom du service d'affectation.")
    site = models.ForeignKey(Site, on_delete=models.CASCADE, help_text="Nom du site d'affectation.")
    societe = models.ForeignKey(Societe, on_delete=models.CASCADE, help_text="Nom de la société d'affectation.")
    actif_p = models.BooleanField(default=True, verbose_name="Actif", help_text="Conducteur actif ?")
    interim_p = models.BooleanField(default=False, verbose_name="Intérim", help_text="Conducteur intérimaire ?")

    objects = models.Manager()
    actifs = ConducteurActiveManager()

    def __str__(self):
        return f"{self.prenom_affichage} {self.nom_affichage}"

    @property
    def nom_complet(self):
        return f"{self.prenom_affichage} {self.nom_affichage}"


    def save(self, *args, **kwargs):
        # Si c'est une création (pas d'ID) ou si les champs slug sont vides
        is_new = self.pk is None
        
        if self.nom:
            if is_new or not self.nom_slug:
                self.nom_slug = self.nom
            self.nom = self.nom.lower()
            
        if self.prenom:
            if is_new or not self.prenom_slug:
                self.prenom_slug = self.prenom
            self.prenom = self.prenom.lower()
        
        super().save(*args, **kwargs)
    
    @property
    def nom_affichage(self):
        return self.nom_slug if self.nom_slug else self.nom
    
    @property
    def prenom_affichage(self):
        return self.prenom_slug if self.prenom_slug else self.prenom

    @property
    def est_actuellement_actif(self):
        if self.actif_p:
            return True
        return False

    @property
    def age(self):
        if not self.date_naissance:
            return None
        hoy = date.today()
        return hoy.year - self.date_naissance.year - ((hoy.month, hoy.day) < (self.date_naissance.month, self.date_naissance.day))

    @property
    def anciennete_jours(self):
        fin = self.date_sortie if self.date_sortie else date.today()
        return (fin - self.date_entree).days 
    
    @property
    def derniere_session_notation(self):
        """Retourne la dernière session de notation pour ce conducteur"""
        return self.notation_set.order_by('-date_notation').first()
    
    @property
    def moyenne_generale(self):
        """Calcule la moyenne générale sur toutes les sessions terminées"""
        sessions = self.notation_set.filter(terminee=True)
        if sessions.exists():
            pourcentages = [s.pourcentage_reussite for s in sessions if s.pourcentage_reussite is not None]
            if pourcentages:
                return round(sum(pourcentages) / len(pourcentages), 2)
        return None
    
    @property
    def nb_sessions_total(self):
        """Nombre total de sessions de notation"""
        return self.notation_set.count()
    
    @property
    def nb_sessions_terminees(self):
        """Nombre de sessions terminées"""
        return self.notation_set.filter(terminee=True).count() 

    def clean(self):
        """Validation métier"""
        erreurs = {}

        # Validation des noms
        if self.nom:
            self.nom = self.nom.strip().title()
        if self.prenom:
            self.prenom = self.prenom.strip().title()
        
        if not self.nom:
            erreurs['nom'] = 'Le nom ne peut pas être vide.'
        if not self.prenom:
            erreurs['prenom'] = 'Le prénom ne peut pas être vide.'

        # Validation des dates
        if self.date_naissance and self.date_naissance >= self.date_entree:
            erreurs['date_naissance'] = "La date de naissance doit être antérieure à la date d'entrée."
        
        if self.date_naissance and self.date_naissance > date.today():
            erreurs['date_naissance'] = 'La date de naissance ne peut pas être dans le futur.'
        
        if self.date_entree > date.today():
            erreurs['date_entree'] = "La date d'entrée ne peut pas être dans le futur."
        
        if self.date_sortie:
            if self.date_sortie <= self.date_entree:
                erreurs['date_sortie'] = "La date de sortie doit être postérieure à la date d'entrée."
            if self.date_sortie > date.today():
                erreurs['date_sortie'] = "La date de sortie ne peut pas être dans le futur."

        # Validation de cohérence
        if not self.actif_p and not self.date_sortie:
            erreurs['date_sortie'] = 'Un conducteur inactif doit avoir une date de sortie.'
        
        if self.date_sortie and self.actif_p:
            erreurs['actif_p'] = 'Un conducteur avec une date de sortie passée ne peut pas être actif.'

        if erreurs:
            raise ValidationError(erreurs)
        
    class Meta:
        verbose_name = "Conducteur"
        verbose_name_plural = "Conducteurs"
        ordering = ['nom', 'prenom']
        indexes = [
            models.Index(fields=['nom', 'prenom']),
            models.Index(fields=['erp_id']),
            models.Index(fields=['actif_p', 'date_sortie']),
            models.Index(fields=['service', 'site']),
        ]

class Notateur(models.Model):
    nom = models.CharField(max_length=255)
    prenom = models.CharField(max_length=255)
    nom_slug = models.CharField(max_length=255, blank=True, help_text="Nom original pour l'affichage")
    prenom_slug = models.CharField(max_length=255, blank=True, help_text="Prénom original pour l'affichage")
    date_entree = models.DateField(null=True, blank=True, help_text="Date d'embauche")
    date_sortie = models.DateField(null=True, blank=True, help_text="Date de fin de contrat")
    service = models.ForeignKey(Service, on_delete=models.CASCADE, help_text="Service d'affectation")

    def save(self, *args, **kwargs):
        # Si c'est une création (pas d'ID) ou si les champs slug sont vides
        is_new = self.pk is None
        
        if self.nom:
            if is_new or not self.nom_slug:
                self.nom_slug = self.nom
            self.nom = self.nom.lower()
            
        if self.prenom:
            if is_new or not self.prenom_slug:
                self.prenom_slug = self.prenom
            self.prenom = self.prenom.lower()
        
        super().save(*args, **kwargs)

    @property
    def nom_affichage(self):
        return self.nom_slug if self.nom_slug else self.nom
    
    @property
    def prenom_affichage(self):
        return self.prenom_slug if self.prenom_slug else self.prenom

        
    def __str__(self):
        return f"{self.prenom_affichage} {self.nom_affichage}"

    @property
    def nom_complet(self):
        return f"{self.prenom_affichage} {self.nom_affichage}"

    @property
    def est_actif(self):
        """Vérifie si le notateur est actuellement actif"""
        return not self.date_sortie or self.date_sortie > date.today()
    
    @property
    def nb_sessions_total(self):
        """Nombre total de sessions de notation créées"""
        return self.notation_set.count()
    
    @property
    def nb_sessions_terminees(self):
        """Nombre de sessions terminées"""
        return self.notation_set.filter(terminee=True).count()
    
    @property
    def nb_conducteurs_notes(self):
        """Nombre de conducteurs différents notés"""
        return self.notation_set.values('conducteur').distinct().count()
    
    @property
    def moyenne_notes_donnees(self):
        """Moyenne des notes données par ce notateur"""
        from django.db.models import Avg
        moyenne = self.notation_set.filter(terminee=True).aggregate(
            avg_pourcentage=Avg('notes_detail__valeur')
        )['avg_pourcentage']
        return round(moyenne, 2) if moyenne else None

    def clean(self):
        """Validation métier"""
        erreurs = {}

        # Validation des noms
        if self.nom:
            self.nom = self.nom.strip().title()
        if self.prenom:
            self.prenom = self.prenom.strip().title()
        
        if not self.nom:
            erreurs['nom'] = 'Le nom ne peut pas être vide.'
        if not self.prenom:
            erreurs['prenom'] = 'Le prénom ne peut pas être vide.'

        # Validation des dates
        if self.date_entree and self.date_entree > date.today():
            erreurs['date_entree'] = "La date d'entrée ne peut pas être dans le futur."
        
        if self.date_sortie:
            if self.date_entree and self.date_sortie <= self.date_entree:
                erreurs['date_sortie'] = "La date de sortie doit être postérieure à la date d'entrée."
            if self.date_sortie > date.today():
                erreurs['date_sortie'] = 'La date de sortie ne peut pas être dans le futur.'

        if erreurs:
            raise ValidationError(erreurs)
        
    class Meta:
        verbose_name = "Notateur"
        verbose_name_plural = "Notateurs"
        ordering = ['nom', 'prenom']
        indexes = [
            models.Index(fields=['nom', 'prenom']),
            models.Index(fields=['date_sortie']),
        ]
        
class CriteresNotation(models.Model):
    nom = models.CharField(max_length=255, help_text="Nom du critère de notation")
    description = models.TextField(blank=True, help_text="Description")
    valeur_mini = models.IntegerField(help_text="Valeur plancher")
    valeur_maxi = models.IntegerField(help_text="Valeur plafond")
    actif = models.BooleanField(default=True, help_text="Critère actuellement utilisé")    
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    def __str__(self):
        return f"{self.nom} {self.valeur_mini}-{self.valeur_maxi}"

    @property
    def plage_valeurs(self):
        return f"{self.valeur_mini} à {self.valeur_maxi}"

    def clean(self):
        """Validation métier"""
        erreurs = {}

        if self.nom:
            self.nom = self.nom.strip()
        if not self.nom:
            erreurs['nom'] = 'Le nom du critère ne peut pas être vide.'

        if self.valeur_mini >= self.valeur_maxi:
            erreurs['valeur_maxi'] = 'La valeur maximale doit être supérieure à la valeur minimale.'
        
        if self.valeur_mini < 0:
            erreurs['valeur_mini'] = 'La valeur minimale ne peut pas être négative.'

        if erreurs:
            raise ValidationError(erreurs)
    
    def desactiver(self):
        """Désactive le critère et nettoie les notes obsolètes"""
        if self.actif:
            self.actif = False
            self.save()
            # Optionnel : supprimer les notes futures pour ce critère
            # Note.objects.filter(critere=self, session__date_notation__gt=date.today()).delete()
    
    def activer(self):
        """Active le critère"""
        if not self.actif:
            self.actif = True
            self.save()
    
    @property
    def nb_notes_actives(self):
        """Nombre de notes actives pour ce critère"""
        return self.note_set.exclude(valeur__isnull=True).count()
    
    @property
    def moyenne_notes(self):
        """Moyenne des notes pour ce critère"""
        notes_avec_valeur = self.note_set.exclude(valeur__isnull=True)
        if notes_avec_valeur.exists():
            total = sum(note.valeur for note in notes_avec_valeur)
            return round(total / notes_avec_valeur.count(), 2)
        return None

        
    class Meta:
        verbose_name = "Critère de notation"
        verbose_name_plural = "Critères de notation"
        ordering = ['nom']
        indexes = [
            models.Index(fields=['nom']),
            models.Index(fields=['actif']),
        ]
class Note(models.Model):
    """Note individuelle pour un critère spécifique"""
    notation = models.ForeignKey('Notation', on_delete=models.CASCADE, help_text="Notation", related_name='notes_detail')
    critere = models.ForeignKey(CriteresNotation, on_delete=models.CASCADE, help_text="Critère évalué")
    valeur = models.IntegerField(null=True, blank=True, help_text="Note attribuée")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    @property
    def date_notation(self):
        return self.notation.date_notation
    
    @property
    def notateur(self):
        return self.notation.notateur
    
    @property
    def conducteur(self):
        return self.notation.conducteur

    def __str__(self):
        return f"{self.conducteur} - {self.critere} : {self.valeur}"

    def clean(self):
        """Validation métier"""
        erreurs = {}
        
        if self.critere and self.valeur is not None:
            if not (self.critere.valeur_mini <= self.valeur <= self.critere.valeur_maxi):
                erreurs['valeur'] = f'La valeur doit être comprise entre {self.critere.valeur_mini} et {self.critere.valeur_maxi}.'
        
        # Vérifier que le critère est actif lors de la création
        if self.critere and not self.critere.actif:
            erreurs['critere'] = 'Impossible de noter sur un critère inactif.'
        
        if erreurs:
            raise ValidationError(erreurs)

    class Meta:
        verbose_name = "Note"
        verbose_name_plural = "Notes"
        unique_together = ['notation', 'critere']
        indexes = [
            models.Index(fields=['notation']),
            models.Index(fields=['critere']),
        ]


class Notation(models.Model):
    """Notation regroupant plusieurs notes"""
    date_notation = models.DateField(help_text="Date de notation")
    notateur = models.ForeignKey(Notateur, on_delete=models.CASCADE, help_text="Notateur")
    conducteur = models.ForeignKey(Conducteur, on_delete=models.CASCADE, help_text="Conducteur évalué")
    commentaire = models.TextField(blank=True, help_text="Commentaire général sur la notation")
    terminee = models.BooleanField(default=False, help_text="Notation terminée")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Notation de {self.conducteur} par {self.notateur} le {self.date_notation}"

    @property
    def notes(self):
        """Retourne toutes les notes de cette session"""
        return self.notes_detail.all()

    @property
    def criteres_actifs(self):
        """Retourne les critères actifs au moment de la notation"""
        return CriteresNotation.objects.filter(actif=True)

    @property
    def notes_par_critere(self):
        """Retourne un dictionnaire {critere_id: note_valeur}"""
        notes = self.notes
        return {note.critere_id: note.valeur for note in notes if note.valeur is not None}

    @property
    def somme_valeurs_maxi(self):
        """Calcule la somme des valeurs maximales des critères actifs"""
        criteres_actifs = self.criteres_actifs
        return sum(critere.valeur_maxi for critere in criteres_actifs)

    @property
    def total_obtenu(self):
        """Calcule le total des points obtenus"""
        notes_avec_valeur = self.notes.exclude(valeur__isnull=True)
        return sum(note.valeur for note in notes_avec_valeur)

    @property
    def score_sur_total(self):
        """Retourne le score sous forme 'obtenu/maximum' (ex: '15/20')"""
        return f"{self.total_obtenu}/{self.somme_valeurs_maxi}"
    
    @property
    def pourcentage_reussite(self):
        """Calcule le pourcentage de réussite"""
        if self.somme_valeurs_maxi == 0:
            return None
        return round((self.total_obtenu / self.somme_valeurs_maxi) * 100, 2)

    @property
    def est_complete(self):
        """Vérifie si tous les critères actifs ont été notés"""
        criteres_actifs_count = self.criteres_actifs.count()
        notes_donnees_count = self.notes.exclude(valeur__isnull=True).count()
        return criteres_actifs_count == notes_donnees_count

    def initialiser_notes(self):
        """Crée les notes vides pour tous les critères actifs"""
        criteres_actifs = self.criteres_actifs
        notes_creees = 0
        for critere in criteres_actifs:
            note, created = Note.objects.get_or_create(
                session=self,
                critere=critere,
                defaults={'valeur': None}
            )
            if created:
                notes_creees += 1
        return notes_creees

    def clean(self):
        """Validation métier"""
        erreurs = {}
        
        if self.date_notation and self.date_notation > date.today():
            erreurs['date_notation'] = 'La date de notation ne peut pas être dans le futur.'
        
        # Vérifier que le notateur est actif
        if self.notateur and not self.notateur.est_actif:
            erreurs['notateur'] = 'Le notateur doit être actif.'
        
        # Vérifier que le conducteur est actif
        if self.conducteur and not self.conducteur.est_actuellement_actif:
            erreurs['conducteur'] = 'Le conducteur doit être actif.'
            
        # Vérifier qu'il n'existe pas déjà une session pour ce conducteur/notateur/date
        if self.pk is None:  # Nouvelle instance
            if Notation.objects.filter(
                conducteur=self.conducteur,
                notateur=self.notateur,
                date_notation=self.date_notation
            ).exists():
                erreurs['__all__'] = 'Une notation existe déjà pour ce conducteur, ce notateur et cette date.'
        
        if erreurs:
            raise ValidationError(erreurs)

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        super().save(*args, **kwargs)
        
        # Initialiser les notes si c'est une nouvelle session
        if is_new:
            notes_creees = self.initialiser_notes()
            return notes_creees
        return 0
    
    def nettoyer_notes_obsoletes(self):
        """Supprime les notes pour les critères devenus inactifs"""
        criteres_inactifs = CriteresNotation.objects.filter(actif=False)
        notes_supprimees = self.notes_detail.filter(critere__in=criteres_inactifs).delete()
        return notes_supprimees[0] if notes_supprimees else 0

    def completer_notes_manquantes(self):
        """Ajoute les notes manquantes pour les nouveaux critères actifs"""
        return self.initialiser_notes()

    class Meta:
        verbose_name = "Notation"
        verbose_name_plural = "Notations"
        unique_together = ['conducteur', 'notateur', 'date_notation']
        ordering = ['-date_notation']
        indexes = [
            models.Index(fields=['date_notation']),
            models.Index(fields=['conducteur', 'date_notation']),
            models.Index(fields=['notateur', 'date_notation']),
            models.Index(fields=['terminee']),
        ]



@receiver(pre_save, sender=Note)
def note_pre_save(sender, instance, **kwargs):
    """Capturer l'ancienne valeur avant sauvegarde pour l'historique"""
    if instance.pk:
        try:
            old_instance = Note.objects.get(pk=instance.pk)
            instance._old_valeur = old_instance.valeur
        except Note.DoesNotExist:
            instance._old_valeur = None
    else:
        instance._old_valeur = None

@receiver(post_save, sender=Note)
def note_post_save(sender, instance, created, **kwargs):
    """Créer un historique lors du changement de valeur"""
    if not created and hasattr(instance, '_old_valeur'):
        if instance._old_valeur != instance.valeur:
            HistoriqueNote.objects.create(
                note=instance,
                ancienne_valeur=instance._old_valeur,
                nouvelle_valeur=instance.valeur
            )

class HistoriqueNotation(models.Model):
    """Historique pour les anciennes notations"""
    notation = models.ForeignKey(Notation, on_delete=models.CASCADE)
    notateur = models.ForeignKey(Notateur, on_delete=models.CASCADE)
    conducteur = models.ForeignKey(Conducteur, on_delete=models.CASCADE)
    critere = models.ForeignKey(CriteresNotation, on_delete=models.CASCADE)
    ancienne_valeur = models.IntegerField(null=True, blank=True)
    nouvelle_valeur = models.IntegerField()
    date_changement = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Historique {self.conducteur} - {self.critere} : {self.ancienne_valeur} → {self.nouvelle_valeur}"

    class Meta:
        verbose_name = "Historique de notation (ancien)"
        verbose_name_plural = "Historiques de notation (anciens)"
        ordering = ['-date_changement']

class HistoriqueNote(models.Model):
    """Historique pour les nouvelles notes"""
    note = models.ForeignKey(Note, on_delete=models.CASCADE)
    ancienne_valeur = models.IntegerField(null=True, blank=True)
    nouvelle_valeur = models.IntegerField()
    date_changement = models.DateTimeField(default=timezone.now)
    
    # Propriétés pour accéder aux données via la note
    @property
    def conducteur(self):
        return self.note.conducteur
    
    @property
    def notateur(self):
        return self.note.notateur
    
    @property
    def critere(self):
        return self.note.critere

    def __str__(self):
        return f"Historique {self.conducteur} - {self.critere} : {self.ancienne_valeur} → {self.nouvelle_valeur}"

    class Meta:
        verbose_name = "Historique de note"
        verbose_name_plural = "Historiques de notes"
        ordering = ['-date_changement']

class HistoriqueSite(models.Model):
    conducteur = models.ForeignKey(Conducteur, on_delete=models.CASCADE)
    site = models.ForeignKey(Site, on_delete=models.CASCADE)
    date_entree = models.DateField()
    date_sortie = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"Historique site {self.conducteur} - {self.site} ({self.date_entree} - {self.date_sortie or 'En cours'})"

    class Meta:
        verbose_name = "Historique de site"
        verbose_name_plural = "Historiques de site"
        ordering = ['-date_entree']
