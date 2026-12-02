from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission, IsAuthenticated, SAFE_METHODS
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import Company, Membership
from .models import Account, JournalEntry
from .serializers import AccountSerializer, JournalEntryCreateSerializer, JournalEntrySerializer, TrialBalanceSerializer
from .services import post_entry, trial_balance


class FinanceScope:
    def visible_company_ids(self,user): return Membership.objects.filter(user=user).values_list('company_id',flat=True)


class AccountWritePermission(BasePermission):
    def has_permission(self,request,view):
        if request.method in SAFE_METHODS: return True
        company_id=request.data.get('company')
        if request.method in ('PUT','PATCH','DELETE'):
            obj=view.get_queryset().filter(pk=view.kwargs.get(view.lookup_field,'')).first()
            if obj is None: return False
            company_id=obj.company_id
        membership=Membership.objects.filter(company_id=company_id,user=request.user).first()
        return membership is not None and membership.role in (Membership.Role.OWNER,Membership.Role.ADMIN)
    def has_object_permission(self,request,view,obj):
        if request.method in SAFE_METHODS: return True
        membership=Membership.objects.filter(company=obj.company,user=request.user).first()
        return membership is not None and membership.role in (Membership.Role.OWNER,Membership.Role.ADMIN)


class AccountViewSet(FinanceScope,viewsets.ModelViewSet):
    lookup_value_regex=r'[0-9a-fA-F-]{36}'
    serializer_class=AccountSerializer; permission_classes=[IsAuthenticated,AccountWritePermission]; http_method_names=['get','post','put','patch','head','options']
    def get_queryset(self): return Account.objects.filter(company_id__in=self.visible_company_ids(self.request.user)).select_related('company')
    def perform_create(self,serializer):
        account=serializer.save()
        from core.models import AuditLog
        AuditLog.objects.create(company=account.company,actor=self.request.user,action='account.created',target_type='Account',target_id=str(account.pk))
    def perform_update(self,serializer):
        account=serializer.save()
        from core.models import AuditLog
        AuditLog.objects.create(company=account.company,actor=self.request.user,action='account.updated',target_type='Account',target_id=str(account.pk))


class JournalWritePermission(BasePermission):
    def has_permission(self,request,view):
        if request.method in SAFE_METHODS: return True
        company_id=request.data.get('company')
        return Membership.objects.filter(company_id=company_id,user=request.user,role__in=[Membership.Role.OWNER,Membership.Role.ADMIN]).exists()


class JournalEntryViewSet(FinanceScope,viewsets.ReadOnlyModelViewSet):
    lookup_value_regex=r'[0-9a-fA-F-]{36}'
    serializer_class=JournalEntrySerializer; permission_classes=[IsAuthenticated,JournalWritePermission]
    def get_queryset(self): return JournalEntry.objects.filter(company_id__in=self.visible_company_ids(self.request.user)).prefetch_related('lines__account').distinct()
    def create(self,request,*args,**kwargs):
        serializer=JournalEntryCreateSerializer(data=request.data); serializer.is_valid(raise_exception=True)
        data=serializer.validated_data; company=Company.objects.filter(pk=data['company'],memberships__user=request.user).first()
        if company is None: raise PermissionDenied('Company membership is required.')
        lines=[]
        for line in data['lines']:
            account=line['_account']; side='debit' if line['debit'] else 'credit'; amount=line['debit'] or line['credit']
            lines.append((account.code,account.name,account.kind,side,amount,line.get('memo','')))
        entry,created=post_entry(company=company,description=data['description'],idempotency_key=data['idempotency_key'],lines=lines,source_type='manual')
        if created:
            from core.models import AuditLog
            AuditLog.objects.create(company=company,actor=request.user,action='journal_entry.posted',target_type='JournalEntry',target_id=str(entry.pk),metadata={'idempotency_key':entry.idempotency_key})
        entry=self.get_queryset().get(pk=entry.pk)
        return Response(JournalEntrySerializer(entry).data,status=status.HTTP_201_CREATED)


class TrialBalanceView(APIView,FinanceScope):
    serializer_class=TrialBalanceSerializer
    permission_classes=[IsAuthenticated]
    def get(self,request):
        company=Company.objects.filter(pk=request.query_params.get('company'),memberships__user=request.user).first()
        if company is None: raise PermissionDenied('Company membership is required; supply its UUID in ?company=.')
        rows=trial_balance(company)
        return Response({'company':str(company.pk),'accounts':[{'code':row['account'].code,'name':row['account'].name,'kind':row['account'].kind,'debit':str(row['debit']),'credit':str(row['credit'])} for row in rows],'total_debit':str(sum((row['debit'] for row in rows),start=0)),'total_credit':str(sum((row['credit'] for row in rows),start=0))})
