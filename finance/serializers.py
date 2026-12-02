from decimal import Decimal

from rest_framework import serializers

from core.models import Company, Membership
from .models import Account, JournalEntry, JournalLine


class AccountSerializer(serializers.ModelSerializer):
    class Meta:
        model=Account
        fields=['id','company','code','name','kind','is_active']
        read_only_fields=['id']
    def validate_company(self,company):
        if self.instance and company.pk!=self.instance.company_id: raise serializers.ValidationError('An account cannot be moved to another company.')
        membership=Membership.objects.filter(company=company,user=self.context['request'].user).first()
        if membership is None or membership.role not in (Membership.Role.OWNER,Membership.Role.ADMIN): raise serializers.ValidationError('Company owner or administrator access is required to manage accounts.')
        return company
    def validate(self,attrs):
        if self.instance and self.instance.lines.exists():
            if attrs.get('code',self.instance.code)!=self.instance.code or attrs.get('kind',self.instance.kind)!=self.instance.kind:
                raise serializers.ValidationError('Account code and type cannot change after the account is used in a journal.')
        return attrs


class JournalLineInputSerializer(serializers.Serializer):
    account=serializers.UUIDField()
    debit=serializers.DecimalField(max_digits=14,decimal_places=2,default=Decimal('0.00'),min_value=Decimal('0.00'))
    credit=serializers.DecimalField(max_digits=14,decimal_places=2,default=Decimal('0.00'),min_value=Decimal('0.00'))
    memo=serializers.CharField(max_length=240,allow_blank=True,required=False)
    def validate(self,attrs):
        if (attrs['debit']>0)==(attrs['credit']>0): raise serializers.ValidationError('Each line must have a positive debit or a positive credit, but not both.')
        return attrs


class JournalEntryCreateSerializer(serializers.Serializer):
    company=serializers.UUIDField()
    description=serializers.CharField(max_length=240)
    idempotency_key=serializers.CharField(max_length=120)
    lines=JournalLineInputSerializer(many=True,min_length=2)
    def validate(self,attrs):
        company_id=attrs['company']; total_debit=Decimal('0.00'); total_credit=Decimal('0.00')
        for line in attrs['lines']:
            account=Account.objects.filter(pk=line['account'],company_id=company_id,is_active=True).first()
            if not account: raise serializers.ValidationError({'lines':'Every account must be active and belong to this company.'})
            line['_account']=account; total_debit+=line['debit']; total_credit+=line['credit']
        if not total_debit or total_debit!=total_credit: raise serializers.ValidationError({'lines':'Debits and credits must be equal and greater than zero.'})
        return attrs


class JournalLineSerializer(serializers.ModelSerializer):
    account_code=serializers.CharField(source='account.code',read_only=True)
    account_name=serializers.CharField(source='account.name',read_only=True)
    class Meta:
        model=JournalLine
        fields=['id','account','account_code','account_name','memo','debit','credit']


class JournalEntrySerializer(serializers.ModelSerializer):
    lines=JournalLineSerializer(many=True,read_only=True)
    class Meta:
        model=JournalEntry
        fields=['id','company','posting_date','description','source_type','source_id','idempotency_key','created_at','lines']
        read_only_fields=fields


class TrialBalanceAccountSerializer(serializers.Serializer):
    code=serializers.CharField(); name=serializers.CharField(); kind=serializers.CharField(); debit=serializers.DecimalField(max_digits=14,decimal_places=2); credit=serializers.DecimalField(max_digits=14,decimal_places=2)


class TrialBalanceSerializer(serializers.Serializer):
    company=serializers.UUIDField(); accounts=TrialBalanceAccountSerializer(many=True); total_debit=serializers.DecimalField(max_digits=16,decimal_places=2); total_credit=serializers.DecimalField(max_digits=16,decimal_places=2)
