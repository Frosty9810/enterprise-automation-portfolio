{{ config(materialized='view') }}

select
    invoice.billed_on,
    invoice.account_id,
    account.account_name,
    account.segment,
    count(*) as invoice_count,
    cast(sum(invoice.amount_cents) as bigint) as billed_cents,
    cast(sum(case when invoice.status = 'paid' then invoice.amount_cents else 0 end) as bigint) as paid_cents
from {{ ref('fct_invoice') }} as invoice
join {{ ref('dim_account') }} as account on invoice.account_id = account.account_id
group by invoice.billed_on, invoice.account_id, account.account_name, account.segment
