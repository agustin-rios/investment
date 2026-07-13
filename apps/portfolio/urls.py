from django.urls import path

from . import apis

urlpatterns = [
    path('health/', apis.HealthCheckApi.as_view(), name='health'),
    path('assets/', apis.AssetListApi.as_view(), name='asset-list'),
    path('portfolios/', apis.PortfolioListApi.as_view(), name='portfolio-list'),
    path('portfolios/<int:portfolio_id>/', apis.PortfolioDetailApi.as_view(), name='portfolio-detail'),
    path('portfolios/<int:portfolio_id>/history/', apis.PortfolioHistoryApi.as_view(), name='portfolio-history'),
]
