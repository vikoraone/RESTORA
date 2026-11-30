import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from core.models import Company


class Account(models.Model):
    class Kind(models.TextChoices): ASSET='asset','Asset'; LIABILITY='liability','Liability'; EQUITY='equity','Equity'; REVENUE='revenue','Revenue'; EXPENSE='expense','Expense'
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    company=models.ForeignKey(Company,on_delete=models.PROTECT,related_name='accounts')
    code=models.CharField(max_length=20)
    name=models.CharField(max_length=120)
    kind=models.CharField(max_length=12,choices=Kind.choices)
    is_active=models.BooleanField(default=True)
    class Meta: constraints=[models.UniqueConstraint(fields=['company','code'],name='account_company_code_unique')]
    def __str__(self): return f'{self.code} · {self.name}'


class JournalEntry(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    company=models.ForeignKey(Company,on_delete=models.PROTECT,related_name='journal_entries')
    posting_date=models.DateField()
    description=models.CharField(max_length=240)
    source_type=models.CharField(max_length=40,blank=True)
    source_id=models.CharField(max_length=100,blank=True)
    idempotency_key=models.CharField(max_length=120)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=['posting_date','created_at']
        constraints=[models.UniqueConstraint(fields=['company','idempotency_key'],name='journal_company_idempotency_unique')]
    def save(self,*args,**kwargs):
        if self.pk and JournalEntry.objects.filter(pk=self.pk).exists(): raise ValueError('Posted journal entries are immutable; post a reversal entry.')
        super().save(*args,**kwargs)
    def delete(self,*args,**kwargs): raise ValueError('Posted journal entries are immutable; post a reversal entry.')
    @property
    def total_debit(self): return sum((line.debit for line in self.lines.all()),Decimal('0.00'))
    @property
    def total_credit(self): return sum((line.credit for line in self.lines.all()),Decimal('0.00'))


class JournalLine(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    entry=models.ForeignKey(JournalEntry,on_delete=models.PROTECT,related_name='lines')
    account=models.ForeignKey(Account,on_delete=models.PROTECT,related_name='lines')
    memo=models.CharField(max_length=240,blank=True)
    debit=models.DecimalField(max_digits=14,decimal_places=2,default=0,validators=[MinValueValidator(Decimal('0.00'))])
    credit=models.DecimalField(max_digits=14,decimal_places=2,default=0,validators=[MinValueValidator(Decimal('0.00'))])
    class Meta:
        constraints=[models.CheckConstraint(condition=(Q(debit__gt=0,credit=0)|Q(credit__gt=0,debit=0)),name='journal_line_one_sided_amount')]
    def save(self,*args,**kwargs):
        if self.pk and JournalLine.objects.filter(pk=self.pk).exists(): raise ValueError('Posted journal lines are immutable.')
        super().save(*args,**kwargs)
    def delete(self,*args,**kwargs): raise ValueError('Posted journal lines are immutable.')
