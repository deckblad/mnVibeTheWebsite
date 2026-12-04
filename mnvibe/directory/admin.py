from django.contrib import admin

from mnvibe.core.admin_helpers import ContentAdmin

from .models import Artist, Label, Promoter, Venue

for model in (Artist, Label, Promoter, Venue):
    admin.site.register(model, ContentAdmin)
