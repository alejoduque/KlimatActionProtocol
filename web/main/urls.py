from django.conf.urls import patterns, include, url
from django.contrib import admin
from django.contrib.sitemaps import views as sitemaps_views
from django.views.decorators.cache import cache_page
from django.views.generic import RedirectView
from django.views.i18n import javascript_catalog

from blog.sitemaps import BlogSitemap
from i18n.views import set_language
from nouns.views import ChannelDetail
from profiles.sitemaps import ProfileSitemap
from spaces.views import DoorView
from premises.sitemaps import ArgumentSitemap, PremiseSitemap

admin.autodiscover()

sitemaps = {
    'blog': BlogSitemap(),
    'user': ProfileSitemap(),
    'argument': ArgumentSitemap(),
    'premise': PremiseSitemap()
}

urlpatterns = patterns('',
    # without the slash these would be read as the name of a claim
    url(r'^(?P<page>admin|login|spaces)$',
        RedirectView.as_view(url='/%(page)s/', permanent=False)),
    url(r'^language/(?P<code>[a-z]{2})$', set_language, name='set_language'),
    # the texts of the live map in the language of the page
    url(r'^jsi18n/$', javascript_catalog, {'packages': ('premises',)},
        name='javascript_catalog'),
    # before the claims: their addresses take any word
    url(r'^spaces/', include('spaces.urls')),
    # the door of ParaNarra, before the claims take every short address
    url(r'^paranarra/?$', DoorView.as_view(), {'slug': 'paranarra'},
        name='paranarra_door'),
    url(r'^', include('newsfeed.urls')),
    url(r'^', include('premises.urls')),
    url(r'^', include('profiles.urls')),
    url(r'^blog/', include('blog.urls')),
    url(r'^nouns/', include('nouns.urls')),
    url(r'^channels/(?P<slug>[-\w]+)$',
        ChannelDetail.as_view(), name="channel_detail"),

    url(r'^admin/', include(admin.site.urls)),
    url(r'^api/', include('api.urls')),

    # Sitemap
    url(r'^sitemap\.xml$',
        cache_page(86400)(sitemaps_views.index),
        {'sitemaps': sitemaps, 'sitemap_url_name': 'sitemaps'}),
    url(r'^sitemap-(?P<section>.+)\.xml$',
        cache_page(86400)(sitemaps_views.sitemap),
        {'sitemaps': sitemaps}, name='sitemaps'),
)
