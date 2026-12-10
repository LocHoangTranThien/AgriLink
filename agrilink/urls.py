from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("pages.urls")),
    path("tai-khoan/", include("accounts.urls")),
    path("san-pham/", include("catalog.urls")),
    path("don-hang/", include("orders.urls")),
    path("gom-don/", include("groupbuy.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
