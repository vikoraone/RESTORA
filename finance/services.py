from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import Account, JournalEntry, JournalLine


def ensure_chart(company):
    defaults=(('1000','Cash and card clearing',Account.Kind.ASSET),('1100','Accounts receivable',Account.Kind.ASSET),('1200','Inventory asset',Account.Kind.ASSET),('2100','Tax payable',Account.Kind.LIABILITY),('2110','CGST payable',Account.Kind.LIABILITY),('2120','SGST payable',Account.Kind.LIABILITY),('2130','IGST payable',Account.Kind.LIABILITY),('2200','Goods received payable',Account.Kind.LIABILITY),('4000','Food and beverage sales',Account.Kind.REVENUE))
    for code,name,kind in defaults:
        Account.objects.get_or_create(company=company,code=code,defaults={'name':name,'kind':kind})


@transaction.atomic
def post_entry(*,company,description,idempotency_key,lines,source_type='',source_id='',posting_date=None):
    company=type(company).objects.select_for_update().get(pk=company.pk)
    posting_date=posting_date or timezone.localdate()
    clean=[]
    for code,name,kind,side,amount,memo in lines:
        amount=Decimal(amount).quantize(Decimal('0.01'))
        if amount<0: raise ValidationError('Journal amounts cannot be negative.')
        account,_=Account.objects.get_or_create(company=company,code=code,defaults={'name':name,'kind':kind})
        clean.append((account,side,amount,memo))
    debit=sum((amount for _,side,amount,_ in clean if side=='debit'),Decimal('0.00'))
    credit=sum((amount for _,side,amount,_ in clean if side=='credit'),Decimal('0.00'))
    if debit<=0 or debit!=credit: raise ValidationError('Journal entry must contain positive, equal debit and credit totals.')
    existing=JournalEntry.objects.filter(company=company,idempotency_key=idempotency_key).first()
    if existing:
        expected=sorted((account.pk,side,amount,memo) for account,side,amount,memo in clean)
        actual=sorted((line.account_id,'debit' if line.debit else 'credit',line.debit or line.credit,line.memo) for line in existing.lines.all())
        if (expected!=actual or existing.description!=description or existing.source_type!=source_type
                or existing.source_id!=source_id or existing.posting_date!=posting_date):
            raise ValidationError('Idempotency key was already used for different journal data.')
        return existing,False
    entry=JournalEntry.objects.create(company=company,posting_date=posting_date,description=description,source_type=source_type,source_id=source_id,idempotency_key=idempotency_key)
    for account,side,amount,memo in clean:
        JournalLine.objects.create(entry=entry,account=account,memo=memo,debit=amount if side=='debit' else 0,credit=amount if side=='credit' else 0)
    return entry,True


def invoice_posting(invoice):
    from .models import Account
    lines=[('1100','Accounts receivable',Account.Kind.ASSET,'debit',invoice.total,'Invoice '+invoice.number),('4000','Food and beverage sales',Account.Kind.REVENUE,'credit',invoice.subtotal,'Sales '+invoice.number)]
    if invoice.tax_total:
        for code,name,value in [('2110','CGST payable',invoice.cgst_total),('2120','SGST payable',invoice.sgst_total),('2130','IGST payable',invoice.igst_total)]:
            if value: lines.append((code,name,Account.Kind.LIABILITY,'credit',value,name+' '+invoice.number))
        if not (invoice.cgst_total or invoice.sgst_total or invoice.igst_total): lines.append(('2100','Tax payable',Account.Kind.LIABILITY,'credit',invoice.tax_total,'Tax '+invoice.number))
    return post_entry(company=invoice.outlet.company,description='Invoice '+invoice.number,idempotency_key=f'invoice:{invoice.pk}',source_type='invoice',source_id=str(invoice.pk),lines=lines)


def payment_posting(payment):
    from .models import Account
    invoice=payment.invoice
    return post_entry(company=invoice.outlet.company,description='Payment for '+invoice.number,idempotency_key=f'payment:{payment.idempotency_key}',source_type='payment',source_id=str(payment.pk),lines=[('1000','Cash and card clearing',Account.Kind.ASSET,'debit',payment.amount,payment.method),('1100','Accounts receivable',Account.Kind.ASSET,'credit',payment.amount,'Payment '+invoice.number)])


def purchase_receipt_posting(purchase_order):
    from .models import Account
    value=sum((line.quantity*line.unit_cost for line in purchase_order.lines.all()),Decimal('0.00')).quantize(Decimal('0.01'))
    if not value: return None
    return post_entry(company=purchase_order.outlet.company,description='Goods received · '+purchase_order.supplier_name,idempotency_key=f'purchase:{purchase_order.pk}',source_type='purchase_receipt',source_id=str(purchase_order.pk),lines=[('1200','Inventory asset',Account.Kind.ASSET,'debit',value,'Purchase '+str(purchase_order.pk)),('2200','Goods received payable',Account.Kind.LIABILITY,'credit',value,purchase_order.supplier_name)])


def trial_balance(company):
    rows=[]
    for account in Account.objects.filter(company=company,is_active=True).order_by('code'):
        totals=JournalLine.objects.filter(account=account).aggregate(debit=Sum('debit'),credit=Sum('credit'))
        rows.append({'account':account,'debit':totals['debit'] or Decimal('0.00'),'credit':totals['credit'] or Decimal('0.00')})
    return rows
