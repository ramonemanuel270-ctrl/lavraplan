from django.core.management.base import BaseCommand
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from core.models import Activity, DailyUpdate

class Command(BaseCommand):
    help = "Cria os grupos Planejamento e Operação com permissões iniciais."

    def handle(self, *args, **options):
        planning, _ = Group.objects.get_or_create(name="Planejamento")
        operation, _ = Group.objects.get_or_create(name="Operação")
        activity_ct = ContentType.objects.get_for_model(Activity)
        update_ct = ContentType.objects.get_for_model(DailyUpdate)
        planning_permissions = Permission.objects.filter(content_type__in=[activity_ct, update_ct])
        operation_permissions = Permission.objects.filter(content_type=update_ct, codename__in=["view_dailyupdate", "add_dailyupdate"])
        planning.permissions.set(planning_permissions)
        operation.permissions.set(operation_permissions)
        self.stdout.write(self.style.SUCCESS("Grupos Planejamento e Operação criados/atualizados."))
        self.stdout.write("Acesse /admin/, crie os usuários e atribua cada um ao grupo correspondente.")
