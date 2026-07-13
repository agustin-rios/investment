"""
Selectors: toda la lógica de lectura/consulta del dominio vive aquí.

Las APIs y los tests nunca arman querysets a mano; llaman a estas funciones.
"""

from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Max, Min, QuerySet
from django.shortcuts import get_object_or_404

from domain.portfolio.models import Asset, AssetPrice, Portfolio, PortfolioAsset


def asset_list() -> QuerySet[Asset]:
    return Asset.objects.all().order_by('name')


def asset_price_date_range_get() -> tuple[date, date] | tuple[None, None]:
    """Primer y último día con precios cargados; usado para acotar los selectores de fecha del view de comparación."""
    bounds = AssetPrice.objects.aggregate(min_date=Min('created_at'), max_date=Max('created_at'))
    return bounds['min_date'], bounds['max_date']


def portfolio_list() -> QuerySet[Portfolio]:
    return Portfolio.objects.all().order_by('name')


def portfolio_get(*, portfolio_id: int) -> Portfolio:
    return get_object_or_404(Portfolio, id=portfolio_id)


def portfolio_asset_list(*, portfolio: Portfolio) -> QuerySet[PortfolioAsset]:
    return PortfolioAsset.objects.filter(portfolio=portfolio).select_related('asset')


def portfolio_history_get(*, portfolio: Portfolio, start_date: date, end_date: date) -> list[dict]:
    """
    Devuelve el valor total y las ponderaciones del portafolio para cada día
    entre start_date y end_date (ambos inclusive).

    Hace exactamente 2 consultas sin importar el tamaño del rango de fechas:
    una para traer los PortfolioAsset del portafolio y otra para traer todos
    los precios del rango. El resto se resuelve en memoria con un diccionario,
    en vez de consultar la base de datos una vez por cada combinación de
    día x activo.
    """
    portfolio_assets = list(portfolio_asset_list(portfolio=portfolio))
    asset_ids = [pa.asset_id for pa in portfolio_assets]

    prices = AssetPrice.objects.filter(
        asset_id__in=asset_ids,
        created_at__range=(start_date, end_date),
    ).values('asset_id', 'created_at', 'price')
    price_by_asset_and_date = {(p['asset_id'], p['created_at']): p['price'] for p in prices}

    history = []
    current_date = start_date
    while current_date <= end_date:
        daily_values = {}
        daily_total = Decimal('0')

        for portfolio_asset in portfolio_assets:
            if portfolio_asset.initial_quantity is None:
                continue

            price = price_by_asset_and_date.get((portfolio_asset.asset_id, current_date))
            if price is None:
                continue

            asset_value = portfolio_asset.initial_quantity * price
            daily_values[portfolio_asset.asset.name] = asset_value
            daily_total += asset_value

        daily_weights = {
            name: (value / daily_total).quantize(Decimal('0.000001'))
            for name, value in daily_values.items()
        } if daily_total > 0 else {}

        history.append({
            'date': current_date,
            'total_value': daily_total.quantize(Decimal('0.0001')),
            'asset_weights': daily_weights,
        })

        current_date += timedelta(days=1)

    return history
