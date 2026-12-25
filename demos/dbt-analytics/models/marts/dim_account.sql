{{ config(materialized='table') }}

select account_id, account_name, segment
from {{ ref('stg_crm_accounts') }}
