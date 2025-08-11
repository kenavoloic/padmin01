from django.contrib import admin
from datetime import date
from django.contrib.auth.models import Group, User
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.urls import reverse
from django.utils.html import format_html
from django.db import models

from .models import Site, Societe, Service, Conducteur, CriteresNotation, Note, Notateur, Notation

@admin.register(Site)
class SiteAdmin(admin.ModelAdmin):
    list_display = ('code_postal','nom')
    list_filter = ('code_postal',)
    readonly_fields = ('created_at',)

@admin.register(Societe)
class SocieteAdmin(admin.ModelAdmin):
    list_display = ('nom',)

@admin.register(Service)    
class ServiceAdmin(admin.ModelAdmin):
    list_display = ('nom',)
    search_fields = ('nom',)
    readonly_fields = ('created_at',)
    
@admin.register(Conducteur)
class ConducteurAdmin(admin.ModelAdmin):
    list_display = ('erp_id', 'nom', 'prenom', 'service', 'site', 'societe', 'actif_p', 'interim_p', 'age_display', 'anciennete_display')
    list_filter = ('actif_p', 'interim_p', 'service', 'site', 'societe', 'date_entree')
    search_fields = ('nom', 'prenom', 'erp_id')
    readonly_fields = ('erp_id', 'age_display', 'anciennete_display', 'nom_complet')
    list_editable = ('actif_p', 'interim_p')
    
    fieldsets = (
        ('Informations personnelles', {
            'fields': ('erp_id', 'nom', 'prenom', 'date_naissance', 'age_display')
        }),
        ('Affectation', {
            'fields': ('service', 'site', 'societe')
        }),
        ('Dates de service', {
            'fields': ('date_entree', 'date_sortie', 'anciennete_display')
        }),
        ('Statut', {
            'fields': ('actif_p', 'interim_p')
        }),
    )
    
    def statut_actif(self, obj):
        if obj.actif_p and (not obj.date_sortie or obj.date_sortie > date.today()):
            return format_html('<span style="color: green;">✓ Actif</span>')
        return format_html('<span style="color: red;">✗ Inactif</span>')
    statut_actif.short_description = 'Statut'
    
    def age_display(self, obj):
        age = obj.age
        return f"{age} ans" if age else "Non renseigné"
    age_display.short_description = 'Âge'
    
    def anciennete_display(self, obj):
        jours = obj.anciennete_jours if obj.anciennete_jours > 0 else 0
        if jours < 365:
            return f"{jours} jours"
        annees = jours // 365
        return f"{annees} an{'s' if annees > 1 else ''}"
    anciennete_display.short_description = 'Ancienneté'
    
    # Actions personnalisées
    actions = ['marquer_actif', 'marquer_inactif']
    
    def marquer_actif(self, request, queryset):
        updated = queryset.update(actif_p=True)
        self.message_user(request, f"{updated} conducteur{'s' if updated > 1 else ''} marqué{'s' if updated > 1 else ''} comme actif{'s' if updated > 1 else ''}.")
    marquer_actif.short_description = "Marquer comme actif"
    
    def marquer_inactif(self, request, queryset):
        updated = queryset.update(actif_p=False)
        self.message_user(request, f"{updated} conducteur{'s' if updated > 1 else ''} marqué{'s' if updated > 1 else ''} comme inactif{'s' if updated > 1 else ''}.")
    marquer_inactif.short_description = "Marquer comme inactif"

@admin.register(Notateur)
class NotateurAdmin(admin.ModelAdmin):
    list_display = ('nom_complet', 'service', 'statut_actif', 'nb_sessions', 'nb_notes_individuelles')
    list_filter = ('service', 'date_entree', 'date_sortie')
    search_fields = ('nom', 'prenom')
    readonly_fields = ('nom_complet',)
    
    fieldsets = (
        ('Informations personnelles', {
            'fields': ('nom', 'prenom', 'nom_complet')
        }),
        ('Affectation', {
            'fields': ('service',)
        }),
        ('Dates de service', {
            'fields': ('date_entree', 'date_sortie')
        }),
    )
    
    def statut_actif(self, obj):
        if obj.est_actif:
            return format_html('<span style="color: green;">✓ Actif</span>')
        return format_html('<span style="color: red;">✗ Inactif</span>')
    statut_actif.short_description = 'Statut'
    
    def nb_sessions(self, obj):
        """Nombre de sessions de notation"""
        return obj.notation_set.count()
    nb_sessions.short_description = 'Sessions'
    
    def nb_notes_individuelles(self, obj):
        """Nombre de notes individuelles données"""
        return obj.note_set.count()
    nb_notes_individuelles.short_description = 'Notes'

@admin.register(CriteresNotation)
class CriteresNotationAdmin(admin.ModelAdmin):
    list_display = ('nom', 'plage_valeurs', 'actif', 'nb_notes', 'created_at')
    list_filter = ('actif', 'created_at')
    search_fields = ('nom', 'description')
    list_editable = ('actif',)
    readonly_fields = ('created_at', 'plage_valeurs')
    
    fieldsets = (
        ('Informations générales', {
            'fields': ('nom', 'description', 'actif')
        }),
        ('Valeurs', {
            'fields': ('valeur_mini', 'valeur_maxi', 'plage_valeurs')
        }),
        ('Métadonnées', {
            'fields': ('created_at',),
            'classes': ('collapse',)
        }),
    )
    
    def nb_notes(self, obj):
        """Nombre de notes utilisant ce critère"""
        return obj.note_set.count()
    nb_notes.short_description = 'Nb notes'
    

class NoteInline(admin.TabularInline):
    """Inline pour afficher les notes dans Notation"""
    model = Note
    extra = 0
    readonly_fields = ('critere', 'created_at', 'updated_at')
    fields = ('critere', 'valeur', 'created_at', 'updated_at')
    
    def has_add_permission(self, request, obj=None):
        # Empêcher l'ajout manuel (les notes sont créées automatiquement)
        return False
    
    def has_delete_permission(self, request, obj=None):
        # Empêcher la suppression manuelle
        return False

@admin.register(Note)
class NoteAdmin(admin.ModelAdmin):
    list_display = ('conducteur_display', 'critere', 'valeur', 'valeur_max', 'notateur_display', 'date_notation_display', 'pourcentage_critere')
    list_filter = ('critere', 'notation__notateur', 'notation__date_notation', 'notation__conducteur__service')
    search_fields = ('notation__conducteur__nom', 'notation__conducteur__prenom', 'critere__nom', 'notation__notateur__nom')
    autocomplete_fields = ('notation', 'critere')
    readonly_fields = ('created_at', 'updated_at', 'pourcentage_critere', 'valeur_max', 
                      'conducteur_display', 'notateur_display', 'date_notation_display')
    
    fieldsets = (
        ('Session', {
            'fields': ('notation', 'conducteur_display', 'notateur_display', 'date_notation_display')
        }),
        ('Notation', {
            'fields': ('critere', 'valeur', 'valeur_max', 'pourcentage_critere')
        }),
        ('Métadonnées', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    def conducteur_display(self, obj):
        return obj.conducteur
    conducteur_display.short_description = 'Conducteur'
    
    def notateur_display(self, obj):
        return obj.notateur
    notateur_display.short_description = 'Notateur'
    
    def date_notation_display(self, obj):
        return obj.date_notation
    date_notation_display.short_description = 'Date notation'
    
    def valeur_max(self, obj):
        """Valeur maximale possible pour ce critère"""
        return obj.critere.valeur_maxi if obj.critere else '-'
    valeur_max.short_description = 'Max'
    
    def pourcentage_critere(self, obj):
        """Pourcentage obtenu pour ce critère"""
        if obj.valeur is not None and obj.critere:
            pourcentage = (obj.valeur / obj.critere.valeur_maxi) * 100
            color = 'green' if pourcentage >= 80 else 'orange' if pourcentage >= 60 else 'red'
            return format_html(
                '<span style="color: {}; font-weight: bold;">{:.1f}%</span>',
                color, pourcentage
            )
        return '-'
    pourcentage_critere.short_description = '%'
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'notation__conducteur', 'notation__notateur', 'critere'
        )

@admin.register(Notation)
class NotationAdmin(admin.ModelAdmin):
    list_display = ('conducteur', 'notateur', 'date_notation', 'score_display', 'pourcentage_display', 'statut_completion', 'terminee')
    list_filter = ('terminee', 'notateur', 'date_notation', 'conducteur__service')
    search_fields = ('conducteur__nom', 'conducteur__prenom', 'notateur__nom', 'notateur__prenom')
    date_hierarchy = 'date_notation'
    autocomplete_fields = ('conducteur', 'notateur')
    readonly_fields = ('created_at', 'updated_at', 'score_display', 'pourcentage_display', 
                      'total_obtenu', 'somme_valeurs_maxi', 'statut_completion')
    list_editable = ('terminee',)
    inlines = [NoteInline]
    
    fieldsets = (
        ('Session', {
            'fields': ('date_notation', 'conducteur', 'notateur', 'terminee')
        }),
        ('Résultats', {
            'fields': ('score_display', 'pourcentage_display', 'total_obtenu', 'somme_valeurs_maxi', 'statut_completion'),
            'classes': ('collapse',)
        }),
        ('Commentaires', {
            'fields': ('commentaire',)
        }),
        ('Métadonnées', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    def score_display(self, obj):
        """Affichage du score sous forme fraction"""
        return obj.score_sur_total
    score_display.short_description = 'Score'
    
    def pourcentage_display(self, obj):
        """Affichage coloré du pourcentage"""
        pourcentage = obj.pourcentage_reussite
        if pourcentage is not None:
            if pourcentage >= 80:
                color = 'green'
                icon = '🟢'
            elif pourcentage >= 60:
                color = 'orange'
                icon = '🟡'
            else:
                color = 'red'
                icon = '🔴'
            
            return format_html(
                '{} <span style="color: {}; font-weight: bold;">{:.1f}%</span>',
                icon, color, pourcentage
            )
        return '-'
    pourcentage_display.short_description = 'Réussite'
    
    def statut_completion(self, obj):
        """Statut de completion de la session"""
        if obj.est_complete:
            return format_html('<span style="color: green;">✅ Complète</span>')
        else:
            notes_manquantes = obj.criteres_actifs.count() - obj.notes.exclude(valeur__isnull=True).count()
            return format_html(
                '<span style="color: orange;">⚠️ {} note{} manquante{}</span>',
                notes_manquantes,
                's' if notes_manquantes > 1 else '',
                's' if notes_manquantes > 1 else ''
            )
    statut_completion.short_description = 'Statut'
    
    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'conducteur', 'notateur'
        )
    
    # Actions personnalisées
    actions = ['marquer_terminee', 'marquer_en_cours', 'initialiser_notes_manquantes']
    
    def marquer_terminee(self, request, queryset):
        """Marquer les sessions sélectionnées comme terminées"""
        updated = queryset.filter(terminee=False).update(terminee=True)
        self.message_user(request, f"{updated} session{'s' if updated > 1 else ''} marquée{'s' if updated > 1 else ''} comme terminée{'s' if updated > 1 else ''}.")
    marquer_terminee.short_description = "Marquer comme terminée"
    
    def marquer_en_cours(self, request, queryset):
        """Marquer les sessions sélectionnées comme en cours"""
        updated = queryset.filter(terminee=True).update(terminee=False)
        self.message_user(request, f"{updated} session{'s' if updated > 1 else ''} marquée{'s' if updated > 1 else ''} comme en cours.")
    marquer_en_cours.short_description = "Marquer comme en cours"
    
    def initialiser_notes_manquantes(self, request, queryset):
        """Réinitialiser les notes pour les sessions sélectionnées"""
        count = 0
        for session in queryset:
            session.initialiser_notes()
            count += 1
        self.message_user(request, f"Notes réinitialisées pour {count} session{'s' if count > 1 else ''}.")
    initialiser_notes_manquantes.short_description = "Réinitialiser les notes"
  
