select billed_on, account_id
from {{ ref('daily_account_billing') }}
group by billed_on, account_id
having count(*) > 1
