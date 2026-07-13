"""
Views de página (HTML), separadas de apis.py (que solo sirve JSON).

Igual que las APIs, nunca arman querysets a mano: llaman a selectors.py y le
pasan el resultado al template.
"""

from django.views.generic import TemplateView

from . import selectors


class PortfolioComparisonView(TemplateView):
    """Página que compara gráficamente 2 portafolios consumiendo /api/portfolios/{id}/history/."""

    template_name = 'portfolio/comparison.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        portfolios = list(selectors.portfolio_list())
        min_date, max_date = selectors.asset_price_date_range_get()

        context['page_config'] = {
            'portfolios': [{'id': p.id, 'name': p.name} for p in portfolios],
            'defaultA': portfolios[0].id if len(portfolios) > 0 else None,
            'defaultB': portfolios[1].id if len(portfolios) > 1 else None,
            'minDate': min_date.isoformat() if min_date else None,
            'maxDate': max_date.isoformat() if max_date else None,
        }
        return context
