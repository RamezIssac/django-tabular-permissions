from django.db import models


class ModelWithCustomPermissions(models.Model):
    name = models.TextField()

    class Meta:
        permissions = [
            ("can_do_something", "Can do something"),
        ]


class ExcludedModel(models.Model):
    """A model hidden from the permissions table through TABULAR_PERMISSIONS_CONFIG."""

    name = models.TextField()
