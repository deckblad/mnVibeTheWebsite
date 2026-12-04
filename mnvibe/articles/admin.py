from django.contrib import admin

from mnvibe.core.admin_helpers import ContentAdmin

from .models import Article

admin.site.register(Article, ContentAdmin)
