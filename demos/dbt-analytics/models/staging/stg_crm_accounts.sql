select
    trim(account_id) as account_id,
    trim(account_name) as account_name,
    lower(trim(segment)) as segment
from {{ ref('crm_accounts') }}
