-- Repeated versions are valid only when their business fields agree.
with payloads as (
    select distinct invoice_id, invoice_version, account_id, billed_on, amount_cents, status
    from {{ ref('stg_billing_deliveries') }}
)

select invoice_id, invoice_version
from payloads
group by invoice_id, invoice_version
having count(*) > 1
