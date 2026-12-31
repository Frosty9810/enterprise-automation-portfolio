select *
from {{ ref('stg_billing_deliveries') }}
where amount_cents < 0 or invoice_version < 1
   or invoice_id = '' or account_id = ''
