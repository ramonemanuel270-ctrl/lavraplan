from django.urls import path
from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("relatorios/", views.reports, name="reports"),
    path("relatorios/apontamentos.csv", views.export_updates_csv, name="export_updates_csv"),
    path("planejamento/", views.activity_list, name="activity_list"),
    path("planejamento/historico-replanejamento/", views.reschedule_history, name="reschedule_history"),
    path("planejamento/andamento/", views.activity_progress, name="activity_progress"),
    path("planejamento/edicao-rapida/", views.activity_quick_edit, name="activity_quick_edit"),
    path("planejamento/<int:pk>/deslocar/", views.activity_shift, name="activity_shift"),
    path("planejamento/nova/", views.activity_create, name="activity_create"),
    path("planejamento/<int:pk>/editar/", views.activity_update, name="activity_update"),
    path("planejamento/<int:pk>/excluir/", views.activity_delete, name="activity_delete"),
    path("atualizacoes/", views.update_list, name="update_list"),
    path("atualizacoes/hoje/", views.update_today, name="update_today"),
    path("atualizacoes/contexto/<int:pk>/", views.update_context, name="update_context"),
    path("atualizacoes/nova/", views.update_create, name="update_create"),
    path("atualizacoes/<int:pk>/corrigir/", views.update_edit, name="update_edit"),
    path("atualizacoes/<int:pk>/analisar/", views.update_review, name="update_review"),
]
