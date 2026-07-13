"""URL configuration for the investment_portfolio project."""
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.portfolio.views import PortfolioComparisonView

urlpatterns = [
    path('', PortfolioComparisonView.as_view(), name='portfolio-comparison'),
    path('admin/', admin.site.urls),
    path('api/', include('apps.portfolio.urls')),
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
]
