with visible_deliveries as (
    select * from {{ ref('billing_deliveries') }}
    where batch_number <= {{ var('billing_batch') | int }}

    {% if var('bad_input') %}
    union all
    select * from {{ ref('billing_bad_deliveries') }}
    {% endif %}
)

select
    delivery_id,
    trim(invoice_id) as invoice_id,
    invoice_version,
    trim(account_id) as account_id,
    try_cast(billed_on as date) as billed_on,
    amount_cents,
    lower(trim(status)) as status
from visible_deliveries
