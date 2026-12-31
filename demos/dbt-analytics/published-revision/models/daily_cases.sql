{{ config(materialized='incremental', incremental_strategy='merge',
          unique_key=['canton', 'observed_on']) }}

select incoming.*, '{{ invocation_id }}' as written_by_run
from {{ source('landing', 'release_window') }} as incoming
{% if is_incremental() %}
left join {{ this }} as stored using (canton, observed_on)
where stored.canton is null
   or (incoming.release_number > stored.release_number
       and incoming.cumulative_cases is distinct from stored.cumulative_cases)
{% endif %}
