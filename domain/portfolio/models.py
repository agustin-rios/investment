from datetime import date

from django.db import models


class BaseModel(models.Model):

    created_at = models.DateField(default=date.today)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Asset(BaseModel):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class Portfolio(BaseModel):
    name = models.CharField(max_length=100, unique=True)
    initial_value = models.DecimalField(max_digits=20, decimal_places=2)

    def __str__(self):
        return self.name


class AssetPrice(BaseModel):
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name='prices')
    price = models.DecimalField(max_digits=20, decimal_places=4)

    class Meta:
        unique_together = ('asset', 'created_at')
        ordering = ['created_at']

    def __str__(self):
        return f'{self.asset.name} @ {self.created_at}: {self.price}'


class PortfolioAsset(BaseModel):
    portfolio = models.ForeignKey(Portfolio, on_delete=models.CASCADE, related_name='portfolio_assets')
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name='portfolio_assets')
    initial_weight = models.DecimalField(max_digits=10, decimal_places=6)
    initial_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)

    class Meta:
        unique_together = ('portfolio', 'asset')

    def __str__(self):
        return f'{self.portfolio.name} - {self.asset.name}'
