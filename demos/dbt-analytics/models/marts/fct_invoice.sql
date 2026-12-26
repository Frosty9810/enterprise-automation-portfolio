{{ config(materialized='incremental', incremental_strategy='merge', unique_key='invoice_id') }}

with latest as (
    select invoice_id, invoice_version, account_id, billed_on, amount_cents, status
    from {{ ref('stg_billing_deliveries') }}
    qualify row_number() over (
        partition by invoice_id order by invoice_version desc, delivery_id desc
    ) = 1
)

select latest.*
from latest
{% if is_incremental() %}
left join {{ this }} as existing on latest.invoice_id = existing.invoice_id
where existing.invoice_id is null or latest.invoice_version > existing.invoice_version
{% endif %}
