"""
Carga activos, precios y pesos de portafolio desde un Excel.

Comando de seed: toda la lógica de carga (crear/actualizar activos y precios,
crear portafolios, calcular cantidades iniciales) vive acá porque es exclusiva
del seed — no la usa ninguna API, así que no tiene sentido en `apps.portfolio`.
"""

import logging
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.portfolio import selectors
from config.exception_handlers import ApplicationError
from domain.portfolio.models import Asset, AssetPrice, Portfolio, PortfolioAsset

logger = logging.getLogger(__name__)

DEFAULT_FILE = Path(settings.BASE_DIR) / 'data' / 'datos.xlsx'


def asset_price_bulk_upsert(*, asset: Asset, prices: dict[date, Decimal]) -> int:
    """Crea o actualiza, en una sola sentencia, el precio de `asset` para cada fecha de `prices`."""
    objs = [AssetPrice(asset=asset, created_at=price_date, price=price) for price_date, price in prices.items()]
    AssetPrice.objects.bulk_create(
        objs,
        update_conflicts=True,
        unique_fields=['asset', 'created_at'],
        update_fields=['price'],
    )
    return len(objs)


def portfolio_initial_quantities_calculate(*, portfolio: Portfolio, at_date: date) -> Portfolio:
    """
    Calcula `initial_quantity` de cada PortfolioAsset del portafolio a partir de
    su `initial_weight`, el `initial_value` del portafolio y el precio del activo
    en `at_date`.

    Lanza ApplicationError (en vez de dejar pasar un DoesNotExist crudo) si a
    algún activo del portafolio le falta el precio de esa fecha, para que quede
    claro qué dato falta en vez de un 500 genérico.
    """
    portfolio_assets = list(selectors.portfolio_asset_list(portfolio=portfolio))

    prices_by_asset_id = {
        price['asset_id']: price['price']
        for price in AssetPrice.objects.filter(
            asset_id__in=[pa.asset_id for pa in portfolio_assets],
            created_at=at_date,
        ).values('asset_id', 'price')
    }

    missing_names = [
        pa.asset.name for pa in portfolio_assets if pa.asset_id not in prices_by_asset_id
    ]
    if missing_names:
        raise ApplicationError(
            f"No se encontró precio en {at_date} para: {', '.join(missing_names)}.",
            extra={'portfolio': portfolio.name, 'date': str(at_date), 'names': missing_names},
        )

    for portfolio_asset in portfolio_assets:
        price = prices_by_asset_id[portfolio_asset.asset_id]
        portfolio_asset.initial_quantity = (portfolio_asset.initial_weight * portfolio.initial_value) / price

    PortfolioAsset.objects.bulk_update(portfolio_assets, ['initial_quantity'])

    return portfolio


@transaction.atomic
def portfolio_load_from_dataframes(
    *,
    df_weights,
    df_prices,
    date_column: str = 'Dates',
    asset_column: str = 'activos',
    initial_value: Decimal,
    start_date: date,
) -> list[Portfolio]:
    """
    Orquesta la carga completa de un dataset (precios + pesos) leído desde Excel:

    1. crea/actualiza los Asset a partir de las columnas de precios,
    2. carga el histórico de precios,
    3. crea un Portfolio por cada columna de pesos (todas menos `asset_column`),
    4. calcula las cantidades iniciales de cada portafolio para `start_date`.

    Es la única función que `Command.handle` necesita llamar.
    """
    price_columns = [col for col in df_prices.columns if col != date_column]

    assets_by_name = {name: Asset.objects.get_or_create(name=name)[0] for name in price_columns}

    # set_index + una lectura por columna evita recorrer todo df_prices (iterrows)
    # una vez por cada activo; pd.Timestamp normaliza el índice sea cual sea su
    # dtype original (datetime64, str, etc.).
    prices_by_date = df_prices.set_index(date_column)
    for name, asset in assets_by_name.items():
        prices = {pd.Timestamp(d).date(): p for d, p in prices_by_date[name].items()}
        asset_price_bulk_upsert(asset=asset, prices=prices)

    # Solo las columnas numéricas son pesos de portafolio (p.ej. 'Fecha' o
    # `asset_column` son metadata, no portafolios).
    portfolio_columns = list(df_weights.select_dtypes(include='number').columns)

    # Una sola pasada por df_weights, reutilizada para cada portafolio en vez
    # de repetir iterrows() una vez por columna.
    weight_rows = [(row[asset_column], row) for _, row in df_weights.iterrows()]

    portfolios = []
    for column in portfolio_columns:
        portfolio, _ = Portfolio.objects.get_or_create(
            name=column,
            defaults={'initial_value': initial_value, 'created_at': start_date},
        )

        weight_sum = Decimal('0')
        for name, row in weight_rows:
            asset = assets_by_name.get(name) or Asset.objects.get_or_create(name=name)[0]
            weight = Decimal(str(row[column]))
            PortfolioAsset.objects.update_or_create(
                portfolio=portfolio, asset=asset, defaults={'initial_weight': weight},
            )
            weight_sum += weight

        if abs(weight_sum - 1) > Decimal('0.001'):
            logger.warning(
                "Los pesos de '%s' suman %s en vez de 1.0 — revisa datos.xlsx.",
                portfolio.name, weight_sum,
            )

        portfolio_initial_quantities_calculate(portfolio=portfolio, at_date=start_date)
        portfolios.append(portfolio)

    return portfolios


class Command(BaseCommand):
    help = 'Carga activos, precios y pesos de portafolio desde un archivo Excel.'

    def add_arguments(self, parser):
        parser.add_argument('--file', default=str(DEFAULT_FILE), help='Ruta al archivo Excel.')
        parser.add_argument('--weights-sheet', default='weights', help='Hoja con los pesos de cada portafolio.')
        parser.add_argument('--prices-sheet', default='Precios', help='Hoja con el histórico de precios.')
        parser.add_argument('--date-column', default='Dates', help="Columna de fecha en la hoja de precios.")
        parser.add_argument('--asset-column', default='activos', help="Columna con el nombre del activo en la hoja de pesos.")
        parser.add_argument(
            '--initial-value', default='1000000000',
            help='Valor inicial (en la moneda del portafolio) para cada portafolio cargado.',
        )
        parser.add_argument(
            '--start-date', default=None,
            help='Fecha (YYYY-MM-DD) para calcular las cantidades iniciales. Por defecto, la primera fecha de la hoja de precios.',
        )

    def handle(self, *args, **options):
        file_path = Path(options['file'])
        if not file_path.exists():
            raise CommandError(f'No se encontró el archivo: {file_path}')

        df_weights = pd.read_excel(file_path, sheet_name=options['weights_sheet'])
        df_prices = pd.read_excel(file_path, sheet_name=options['prices_sheet'])

        start_date = (
            datetime.strptime(options['start_date'], '%Y-%m-%d').date()
            if options['start_date']
            else df_prices[options['date_column']].min().date()
        )

        try:
            portfolios = portfolio_load_from_dataframes(
                df_weights=df_weights,
                df_prices=df_prices,
                date_column=options['date_column'],
                asset_column=options['asset_column'],
                initial_value=Decimal(options['initial_value']),
                start_date=start_date,
            )
        except ApplicationError as exc:
            raise CommandError(exc.message) from exc

        names = ', '.join(p.name for p in portfolios)
        self.stdout.write(self.style.SUCCESS(f'Cargados {len(portfolios)} portafolio(s): {names}'))
