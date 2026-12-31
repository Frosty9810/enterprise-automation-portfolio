{{ config(materialized='incremental', incremental_strategy='merge',
          unique_key=['canton', 'week_start']) }}

with closings as (
    select
        canton,
        cast(date_trunc('week', observed_on) as date) as week_start,
        max(observed_on) as last_observed_on,
        count(*) as observation_count,
        arg_max(cumulative_cases, observed_on) as closing_cases
    from {{ ref('daily_cases') }}
    group by canton, week_start
)
select closings.*, '{{ invocation_id }}' as written_by_run
from closings
{% if is_incremental() %}
left join {{ this }} as stored using (canton, week_start)
where stored.canton is null
   or closings.last_observed_on is distinct from stored.last_observed_on
   or closings.observation_count is distinct from stored.observation_count
   or closings.closing_cases is distinct from stored.closing_cases
{% endif %}
