import { reviewCrmDuplicates } from './crm-duplicate-review.mjs';
import { crmDuplicateReviewFixture } from './crm-duplicate-fixture.mjs';
console.log(JSON.stringify(reviewCrmDuplicates(structuredClone(crmDuplicateReviewFixture)), null, 2));
