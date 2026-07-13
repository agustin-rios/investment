"""
APIs: capa HTTP delgada. Solo valida entrada, llama a selectors y serializa
la salida — nunca contiene lógica de negocio (eso vive en selectors.py).
"""

from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from . import selectors


class HealthCheckApi(APIView):
    """Usado por los healthchecks de docker-compose para saber si el servicio está listo."""

    def get(self, request):
        return Response({'status': 'ok'})


class AssetListApi(APIView):
    class OutputSerializer(serializers.Serializer):
        id = serializers.IntegerField()
        name = serializers.CharField()

    def get(self, request):
        assets = selectors.asset_list()
        data = self.OutputSerializer(assets, many=True).data
        return Response(data)


class PortfolioListApi(APIView):
    class OutputSerializer(serializers.Serializer):
        id = serializers.IntegerField()
        name = serializers.CharField()
        initial_value = serializers.DecimalField(max_digits=20, decimal_places=2)
        created_at = serializers.DateField()

    def get(self, request):
        portfolios = selectors.portfolio_list()
        data = self.OutputSerializer(portfolios, many=True).data
        return Response(data)


class PortfolioDetailApi(APIView):
    class AssetSerializer(serializers.Serializer):
        id = serializers.IntegerField(source='asset.id')
        name = serializers.CharField(source='asset.name')
        initial_weight = serializers.DecimalField(max_digits=10, decimal_places=6)
        initial_quantity = serializers.DecimalField(max_digits=20, decimal_places=6, allow_null=True)

    class OutputSerializer(serializers.Serializer):
        id = serializers.IntegerField()
        name = serializers.CharField()
        initial_value = serializers.DecimalField(max_digits=20, decimal_places=2)
        created_at = serializers.DateField()
        assets = serializers.SerializerMethodField()

        def get_assets(self, portfolio):
            portfolio_assets = selectors.portfolio_asset_list(portfolio=portfolio)
            return PortfolioDetailApi.AssetSerializer(portfolio_assets, many=True).data

    def get(self, request, portfolio_id):
        portfolio = selectors.portfolio_get(portfolio_id=portfolio_id)
        data = self.OutputSerializer(portfolio).data
        return Response(data)


class PortfolioHistoryApi(APIView):
    class FilterSerializer(serializers.Serializer):
        start_date = serializers.DateField()
        end_date = serializers.DateField()

        def validate(self, attrs):
            if attrs['start_date'] > attrs['end_date']:
                raise serializers.ValidationError('start_date debe ser anterior o igual a end_date.')
            return attrs

    class OutputSerializer(serializers.Serializer):
        date = serializers.DateField()
        total_value = serializers.DecimalField(max_digits=20, decimal_places=4)
        asset_weights = serializers.DictField(child=serializers.DecimalField(max_digits=10, decimal_places=6))

    def get(self, request, portfolio_id):
        filters_serializer = self.FilterSerializer(data=request.query_params)
        filters_serializer.is_valid(raise_exception=True)

        portfolio = selectors.portfolio_get(portfolio_id=portfolio_id)
        history = selectors.portfolio_history_get(
            portfolio=portfolio,
            **filters_serializer.validated_data,
        )

        data = self.OutputSerializer(history, many=True).data
        return Response(data)
