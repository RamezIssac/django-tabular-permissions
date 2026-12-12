from collections import OrderedDict
from itertools import chain

from django import VERSION
from django.apps import apps
from django.contrib.auth import get_permission_codename
from django.contrib.auth.models import Permission
from django.contrib.admin.widgets import FilteredSelectMultiple
from django.contrib.contenttypes.models import ContentType
from django.forms import SelectMultiple
from django.template.loader import get_template
from django.utils.encoding import force_str
from django.utils.html import format_html, format_html_join
from .app_settings import EXCLUDE_FUNCTION, EXCLUDE_APPS, \
    EXCLUDE_MODELS, TEMPLATE, USE_FOR_CONCRETE, TRANSLATION_FUNC, APPS_CUSTOMIZATION_FUNC, \
    CUSTOM_PERMISSIONS_CUSTOMIZATION_FUNC
from .helpers import get_perm_name


def get_reminder_permissions_iterator(choices, reminder_perms):
    reminder_perms_list = reminder_perms.values()
    l = []
    for c in choices:
        if c[0] in reminder_perms_list:
            l.append(c)
    return l


class TabularPermissionsWidget(FilteredSelectMultiple):
    class Media:
        js = ('tabular_permissions/tabular_permissions.js',)

    def __init__(self, verbose_name, is_stacked, input_name='user_permissions', attrs=None, choices=()):
        super().__init__(verbose_name, is_stacked, attrs, choices)
        self.managed_perms = []
        self.input_name = input_name  # in case of UserAdmin, it's 'user_permissions', GroupAdmin it's 'permissions'
        self.hide_original = True

    def render(self, name, value, attrs=None, renderer=None):
        choices = self.choices
        apps_available = OrderedDict()  # []  # main container to send to template
        user_permissions = Permission.objects.filter(id__in=value or []).values_list('id', flat=True)
        all_perms = Permission.objects.all().values('id', 'codename', 'content_type_id').order_by('codename')
        excluded_perms = set()
        codename_id_map = {}
        for p in all_perms:
            codename_id_map['{}_{}'.format(p['codename'], p['content_type_id'])] = p['id']

        # reminder_perms used to detect if the tabular permissions covers all permissions,
        # if true, we don't need to make the default widget visible.
        reminder_perms = codename_id_map.copy()

        # a global flag to either show or hide the other permission column in the table
        custom_permissions_available = False

        for app in apps.get_app_configs():
            app_dict = {'verbose_name': force_str(app.verbose_name),
                        'label': app.label,
                        'models': OrderedDict()}

            for model_name in app.models:
                model_custom_permissions = []
                model_custom_permissions_ids = []

                model = app.models[model_name]
                ct_id = ContentType.objects.get_for_model(model,
                                                          for_concrete_model=USE_FOR_CONCRETE).pk

                view_perm_name = get_perm_name(model_name, 'view')
                add_perm_name = get_perm_name(model_name, 'add')
                change_perm_name = get_perm_name(model_name, 'change')
                delete_perm_name = get_perm_name(model_name, 'delete')

                view_perm_id = codename_id_map.get(f'{view_perm_name}_{ct_id}',
                                                   False) if 'view' in model._meta.default_permissions else False
                add_perm_id = codename_id_map.get(f'{add_perm_name}_{ct_id}',
                                                  False) if 'add' in model._meta.default_permissions else False
                change_perm_id = codename_id_map.get(f'{change_perm_name}_{ct_id}',
                                                     False) if 'change' in model._meta.default_permissions else False
                delete_perm_id = codename_id_map.get(f'{delete_perm_name}_{ct_id}',
                                                     False) if 'delete' in model._meta.default_permissions else False

                extra_default_permissions = []
                for action in model._meta.default_permissions:
                    if action in {'view', 'add', 'change', 'delete'}:
                        continue
                    extra_default_permissions.append(
                        (
                            get_permission_codename(action, model._meta),
                            "Can %s %s" % (action, model._meta.verbose_name_raw),
                        )
                    )

                if model._meta.permissions or extra_default_permissions:
                    custom_permissions_available = True
                    for codename, perm_name in chain(model._meta.permissions, extra_default_permissions):
                        c_perm_id = codename_id_map.get(f'{codename}_{ct_id}', False)
                        verbose_name = TRANSLATION_FUNC(codename, perm_name, ct_id)
                        model_custom_permissions.append(
                            (codename, verbose_name, c_perm_id)
                        )
                        model_custom_permissions_ids.append(c_perm_id)

                if (
                        view_perm_id or add_perm_id or change_perm_id or delete_perm_id or model_custom_permissions):
                    excluded_perms.update(
                        [view_perm_id, add_perm_id, change_perm_id, delete_perm_id] + model_custom_permissions_ids)
                    reminder_perms.pop(f'{view_perm_name}_{ct_id}', False)
                    reminder_perms.pop(f'{add_perm_name}_{ct_id}', False)
                    reminder_perms.pop(f'{change_perm_name}_{ct_id}', False)
                    reminder_perms.pop(f'{delete_perm_name}_{ct_id}', False)
                    for c, v, _id in model_custom_permissions:
                        reminder_perms.pop(f'{c}_{ct_id}', False)

                    # Because the logic of exclusion should/would work on both the tabular_permissin widget
                    # and the normal widget
                    # ie bydefautlwe exclude the session, admin log permissions and we dont want that on either widgets
                    if app.label in EXCLUDE_APPS \
                            or model_name in EXCLUDE_MODELS \
                            or EXCLUDE_FUNCTION(model):
                        continue

                    app_dict['models'][model_name] = {
                        'model_name': model_name,
                        'model': model,
                        'label': force_str(model._meta.label_lower.replace('.', '_')),
                        'verbose_name_plural': force_str(model._meta.verbose_name_plural),
                        'verbose_name': force_str(model._meta.verbose_name),
                        'view_perm_id': view_perm_id,
                        'view_perm_name': view_perm_name,
                        'add_perm_id': add_perm_id,
                        'add_perm_name': add_perm_name,
                        'change_perm_id': change_perm_id,
                        'change_perm_name': change_perm_name,
                        'delete_perm_id': delete_perm_id,
                        'delete_perm_name': delete_perm_name,
                        'custom_permissions': model_custom_permissions,
                    }

            if app.models:
                apps_available[app.label] = app_dict
        if VERSION >= (2, 1, 0) and custom_permissions_available:
            colspan = 7
        elif VERSION >= (2, 1, 0) or custom_permissions_available:
            colspan = 6
        else:
            colspan = 5

        apps_available = APPS_CUSTOMIZATION_FUNC(apps_available)
        request_context = {'apps_available': apps_available, 'user_permissions': user_permissions,
                           'codename_id_map': codename_id_map, 'input_name': self.input_name,
                           'custom_permissions_available': custom_permissions_available,
                           'colspan': colspan,
                           'django_supports_view_permissions': VERSION >= (2, 1, 0), }
        body = get_template(TEMPLATE).render(request_context)
        self.managed_perms = excluded_perms
        if reminder_perms:
            self.hide_original = False

        reminder_choices = get_reminder_permissions_iterator(choices, reminder_perms)

        # filter the left over permission
        reminder_choices = CUSTOM_PERMISSIONS_CUSTOMIZATION_FUNC(reminder_choices)
        if not reminder_choices:
            attrs['style'] = " display:none "
            # switching to "normal" SelectMultiple as FilteredSelectMultiple will render the widget even
            # if the style=display:none
            original_class = SelectMultiple(attrs, reminder_choices)
        else:
            original_class = FilteredSelectMultiple(self.verbose_name, self.is_stacked, attrs, reminder_choices)

        output = original_class.render(name, value, attrs, renderer)

        hidden_inputs = self.hidden_grants_html(name, user_permissions, apps_available, reminder_choices)
        return format_html('<div class="tabular-permissions">{}<div class="tabular-permissions-other">{}</div>{}</div>',
                           body, output, hidden_inputs)

    @staticmethod
    def hidden_grants_html(name, granted_ids, apps_available, reminder_choices):
        """Hidden inputs posting back granted permissions that neither the table nor the leftover widget shows."""
        shown_ids = {str(c[0]) for c in reminder_choices} | {
            str(perm_id)
            for app in apps_available.values()
            for model in app['models'].values()
            for perm_id in (model['view_perm_id'], model['add_perm_id'], model['change_perm_id'],
                            model['delete_perm_id'], *(c[2] for c in model['custom_permissions']))
        }
        return format_html_join('', '<input type="hidden" name="{}" value="{}">',
                                ((name, perm_id) for perm_id in granted_ids if str(perm_id) not in shown_ids))
