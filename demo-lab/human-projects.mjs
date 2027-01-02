/** Local human-centered prototypes. All defaults are invented examples, not measured public data. */
const number=(v,label,max=100000)=>{if(typeof v!=='number'||!Number.isFinite(v)||v<0||v>max)throw Error(`${label} must be between 0 and ${max}.`);return v;};
const positive=(v,l,max=100000)=>{number(v,l,max);if(v<0.000001)throw Error(`${l} must be at least 0.000001.`);return v;};
const values=(v,l)=>{if(!Array.isArray(v)||!v.length||v.length>100)throw Error(`${l} needs 1 to 100 numbers.`);return v.map(x=>number(x,l));};
const clock=v=>{const m=Math.round(v*60);return `${String(Math.floor(m/60)).padStart(2,'0')}:${String(m%60).padStart(2,'0')}`;};
const sum=a=>a.reduce((a,b)=>a+b,0),round=n=>Math.round(n*100)/100;
// Compare the displayed decimal inputs in common integer units. This preserves
// genuine small differences without treating floating-point addition noise as weight.
function decimalDifference(items, reference, referenceCount = 1) {
  const parts = [...items, reference].map(value => {
    const [mantissa, exponent = '0'] = String(value).split('e');
    const [whole, fraction = ''] = mantissa.split('.');
    return {digits: BigInt(whole + fraction), power: Number(exponent) - fraction.length};
  });
  const power = Math.min(...parts.map(part => part.power));
  const units = parts.map(part => part.digits * 10n ** BigInt(part.power - power));
  const target = units.pop() * BigInt(referenceCount);
  const delta = units.reduce((total, value) => total + value, -target);
  return Number(delta.toString() + 'e' + power);
}
const median=a=>{const b=[...a].sort((a,b)=>a-b);return(b[Math.floor((b.length-1)/2)]+b[Math.floor(b.length/2)])/2;};
const row=(label,value)=>({label,value:round(value)});
const result=(summary,rows,unit,details={})=>({summary,rows,unit,details});
export const humanModels={
 'LIFE-01':x=>{const hours=values(x.hours,'Hours'),total=sum(hours),free=24-total;return result(free>=0?`${round(free)} hours remain unallocated. Leave room for rest and the unexpected.`:`This plan exceeds one day by ${round(-free)} hours.`,[...hours.map((v,i)=>row(['Sleep','Work','Care','Travel'][i]||`Activity ${i+1}`,v)),row('Unallocated',Math.max(0,free))],'hours',{overbooked:free<0});},
 'LIFE-02':x=>{const total=number(x.cents,'Total cents'),people=positive(x.people,'People',100);if(!Number.isInteger(total)||!Number.isInteger(people))throw Error('Use whole cents and people.');const base=Math.floor(total/people),extra=total%people;return result('An exact split, with leftover cents distributed one at a time.',Array.from({length:people},(_,i)=>row(`Person ${i+1}`,base+(i<extra?1:0))),'cents',{total});},
 'LIFE-03':x=>{const ages=values(x.days,'Days until use-by reminder'),limit=number(x.soon,'Reminder window',30);return result('Plan around the items with the nearest reminder dates. Dates alone do not establish food safety.',[row('Use soon reminders',ages.filter(v=>v<=limit).length),row('Later reminders',ages.filter(v=>v>limit).length)],'items',{nextItem:ages.indexOf(Math.min(...ages))+1});},
 'TRIP-01':x=>{const walks=values(x.walks,'Walk minutes'),rest=number(x.rest,'Rest per stop',180),available=positive(x.available,'Day time',1440),needed=sum(walks)+rest*walks.length;return result(needed<=available?'This sample day leaves breathing room.':'This sample day needs fewer stops or more time.',[row('Walking',sum(walks)),row('Rest',rest*walks.length),row('Time left',Math.max(0,available-needed))],'minutes',{fits:needed<=available,overBy:Math.max(0,needed-available)});},
 'TRIP-02': x => {
   const weights = values(x.weights, 'Item weights');
   const limit = positive(x.limit, 'Bag limit', 100);
   const total = sum(weights);
   const delta = decimalDifference(weights, limit);
   const decision = delta <= 0 ? 'Within your entered limit.' : 'Over your entered limit; reconsider an item.';
   return result(`${round(total)} kg packed. ${decision}`,
     [row('Packed', total), row('Room left', Math.max(0, -delta))], 'kg', {overBy: Math.max(0, delta)});
 },
 'TRIP-03':x=>{const times=values(x.times,'Route minutes'),stairs=values(x.stairs,'Stair segments'),penalty=number(x.penalty,'Personal stair penalty',120);if(times.length!==stairs.length)throw Error('Give every route a time and stair count.');const scores=times.map((v,i)=>v+stairs[i]*penalty);return result(`Route ${scores.indexOf(Math.min(...scores))+1} has the lowest score under your preferences. Verify real accessibility separately.`,scores.map((v,i)=>row(`Route ${i+1}`,v)),'weighted points',{method:'minutes + stair segments × personal penalty'});},
 'LIFE-04':x=>{const starts=values(x.starts,'Start hours'),ends=values(x.ends,'End hours');if(starts.length!==ends.length||starts.some((v,i)=>v>=ends[i]||ends[i]>24))throw Error('Use matching start/end hours within one day.');const start=Math.max(...starts),end=Math.min(...ends),overlap=Math.max(0,end-start);return result(overlap?`Shared time from ${clock(start)} to ${clock(end)}.`:'No common window in these sample schedules.',[row('Shared availability',overlap)],'hours',{start,end,overlap});},
 'LIFE-05':x=>{const pages=number(x.pages,'Pages remaining'),daily=positive(x.daily,'Pages per reading day',1000);return result(`At this chosen pace, plan for ${Math.ceil(pages/daily)} reading days. No streak required.`,[row('Remaining',pages),row('Per reading day',daily)],'pages',{days:Math.ceil(pages/daily)});},
 'LIFE-06':x=>{const sessions=values(x.sessions,'Learning session minutes'),goal=positive(x.goal,'Chosen weekly minutes');return result(`${round(sum(sessions)/goal*100)}% of your chosen learning time. Adjust the goal to your life.`,sessions.map((v,i)=>row(`Session ${i+1}`,v)),'minutes',{total:sum(sessions),remaining:Math.max(0,goal-sum(sessions))});},
 'CARE-01':x=>{const loads=values(x.loads,'Current tasks'),capacity=positive(x.capacity,'Voluntary task limit',100);const eligible=loads.map((v,i)=>({v,i})).filter(o=>o.v<capacity).sort((a,b)=>a.v-b.v||a.i-b.i);return result(eligible.length?`Ask helper ${eligible[0].i+1} first, then confirm consent.`:'Everyone is at the entered limit; leave the task unassigned.',loads.map((v,i)=>row(`Helper ${i+1}`,v)),'tasks',{suggested:eligible[0]?.i??null,assigned:false});},
 'CARE-02':x=>{const offered=values(x.offered,'Available volunteer hours'),need=positive(x.need,'Hours needed',1000);const total=sum(offered);return result(total>=need?'Enough offered time to discuss a rota.':'There is a time gap; ask before adding work.',[row('Offered',total),row('Needed',need)],'hours',{gap:Math.max(0,need-total),scheduled:false});},
 'LIFE-07':x=>{const repair=number(x.repair,'Repair quote'),replacement=positive(x.replacement,'Replacement quote'),months=positive(x.months,'Estimated added months',240);return result('Compare the entered quotes and your own expected useful life. This does not assess safety or repairability.',[row('Repair',repair),row('Replacement',replacement)],'cost units',{repairPerAddedMonth:round(repair/months),difference:round(replacement-repair)});},
 'DATA-01': x => {
   const weekly = values(x.weekly, 'Weekly litres');
   const baseline = positive(x.baseline, 'Comparison litres');
   const avg = sum(weekly) / weekly.length;
   const delta = decimalDifference(weekly, baseline, weekly.length);
   let comparison = 'The average matches your entered comparison.';
   if (delta !== 0) {
     const percentage = round(Math.abs(delta) / weekly.length / baseline * 100);
     const amount = percentage === 0 ? 'Less than 0.01%' : percentage + '%';
     comparison = `${amount} ${delta < 0 ? 'below' : 'above'} your entered comparison.`;
   }
   return result(`Observed sample average: ${round(avg)} litres. ${comparison}`,
     weekly.map((value, i) => row(`Week ${i + 1}`, value)), 'litres', {mean: round(avg), sampleSize: weekly.length});
 },
 'DATA-02':x=>{const daily=values(x.daily,'Daily kWh'),rate=number(x.rate,'Cost per kWh',1000);return result(`The entered usage costs ${round(sum(daily)*rate)} cost units before fixed charges.`,daily.map((v,i)=>row(`Day ${i+1}`,v)),'kWh',{usage:round(sum(daily)),cost:round(sum(daily)*rate),sampleSize:daily.length});},
 'CARE-03':x=>{const shared=values(x.shared,'Permission flags');if(shared.some(v=>v!==0&&v!==1))throw Error('Permission flags must be 0 or 1.');return result('Only explicitly permitted memories are included in this proposed collection. Nothing is uploaded.',[row('Permission recorded',sum(shared)),row('Keep private',shared.length-sum(shared))],'memories',{published:false});},
 'CARE-04':x=>{const flags=values(x.flags,'Access observations');if(flags.some(v=>![0,1,2].includes(v)))throw Error('Use 0 unknown, 1 observed available, 2 observed unavailable.');return result('Unknown access information stays unknown. Confirm current details with the place before a visit.',[row('Unknown',flags.filter(v=>v===0).length),row('Reported available',flags.filter(v=>v===1).length),row('Reported unavailable',flags.filter(v=>v===2).length)],'observations',{certified:false});},
 'DATA-03':x=>{const a=values(x.minutes,'Daily minutes'),avg=sum(a)/a.length;return result(`Mean ${round(avg)}, median ${round(median(a))} minutes. Compare both when one large day changes the picture.`,a.map((v,i)=>row(`Day ${i+1}`,v)),'minutes',{mean:round(avg),median:round(median(a)),min:Math.min(...a),max:Math.max(...a),sampleSize:a.length});},
 'DATA-04':x=>{const scores=values(x.scores,'Survey responses');if(scores.some(v=>!Number.isInteger(v)||v>5))throw Error('Use whole ratings 1–5, or 0 for no response.');const answered=scores.filter(v=>v>0);return result(answered.length?`${answered.length} of ${scores.length} answered. Missing responses are excluded from the average.`:'No answers yet; an average would be misleading.',[1,2,3,4,5].map(v=>row(`Rating ${v}`,scores.filter(s=>s===v).length)),'responses',{mean:answered.length?round(sum(answered)/answered.length):null,missing:scores.length-answered.length});},
 'DATA-05':x=>{const a=values(x.minutes,'Activity minutes');if(a.length<2)throw Error('Enter at least two observations.');const mid=Math.floor(a.length/2),first=sum(a.slice(0,mid))/mid,last=sum(a.slice(mid))/(a.length-mid);return result('A descriptive comparison of two parts of your sample. A quiet day is not a failure, and this does not explain causes.',a.map((v,i)=>row(`Observation ${i+1}`,v)),'minutes',{firstMean:round(first),secondMean:round(last),difference:round(last-first)});},
 'DATA-06':x=>{const a=values(x.areaA,'Area A journey times'),b=values(x.areaB,'Area B journey times');return result('Compare reported journey times, while keeping sample size and selection bias visible.',[row('Area A median',median(a)),row('Area B median',median(b))],'minutes',{sampleA:a.length,sampleB:b.length,medianGap:round(median(b)-median(a)),causalClaim:false});}
};
const field=(key,label,value)=>({key,label,value,type:Array.isArray(value)?'list':'number'});
const specs=[
 ['LIFE-01','Room for Life','Everyday life','Make room in a day without grading yourself.','Sleep, work, care and travel can consume more time than a calendar makes visible.',[field('hours','Sleep, work, care, travel hours',[8,8,3,1])]],
 ['LIFE-02','Shared Table','Everyday life','Split a meal fairly, down to the last cent.','Friends can inspect an exact equal split before deciding how they want to pay.',[field('cents','Total in cents',1001),field('people','People sharing',3)]],
 ['LIFE-03','Pantry First','Everyday life','A gentle reminder of what to plan around next.','Keep reminder dates visible without presenting them as food-safety decisions.',[field('days','Days until item reminders',[1,5,2,8]),field('soon','Soon window in days',2)]],
 ['TRIP-01','Gentle Day','Travel and belonging','Leave room to breathe between places.','A day out should include rest, not just a list of attractions.',[field('walks','Walking segments in minutes',[25,40,20]),field('rest','Rest minutes per stop',20),field('available','Available day minutes',180)]],
 ['TRIP-02','Pack Light','Travel and belonging','Know what your bag carries before you do.','Compare entered item weights against your own bag limit.',[field('weights','Item weights in kg',[2,1.5,0.8,3]),field('limit','Chosen bag limit in kg',8)]],
 ['TRIP-03','Your Way There','Travel and belonging','A route comparison that listens to your preferences.','Minutes alone can hide stairs and other effort; choose your own tradeoff.',[field('times','Route times in minutes',[15,22,30]),field('stairs','Stair segments by route',[3,0,1]),field('penalty','Added points per stair segment',5)]],
 ['LIFE-04','Together Time','Everyday life','Find a moment that works for everyone.','Compare voluntary availability in the same local day and timezone.',[field('starts','Start hours for each person',[9,11,10]),field('ends','End hours for each person',[14,15,13])]],
 ['LIFE-05','Book Nest','Everyday life','A reading plan with no guilt attached.','Use a chosen reading pace to make a long book feel manageable.',[field('pages','Pages remaining',240),field('daily','Pages per reading day',15)]],
 ['LIFE-06','Little Lessons','Everyday life','Make learning visible in small pieces.','Short learning sessions count too; the goal belongs to the learner.',[field('sessions','Session minutes',[10,20,15]),field('goal','Chosen weekly minutes',90)]],
 ['CARE-01','Care Circle','Community care','Ask for help without overloading one person.','Suggest the least-loaded willing helper below an entered limit; never assign automatically.',[field('loads','Current tasks per helper',[2,0,1]),field('capacity','Voluntary task limit',3)]],
 ['CARE-02','Neighbour Hours','Community care','See the gap before asking people for more.','Match offered volunteer time against a community activity’s needs.',[field('offered','Hours offered by volunteers',[2,1,3]),field('need','Hours the activity needs',8)]],
 ['LIFE-07','Second Life','Everyday life','Give a repair decision some context.','Compare quotes and your estimated added useful life without assuming the cheaper choice is always better.',[field('repair','Repair quote in cost units',40),field('replacement','Replacement quote',120),field('months','Estimated added months',12)]],
 ['DATA-01','Water Notes','Data stories','A small data story about everyday resource use.','Compare a sample of weekly readings with a user-entered baseline.',[field('weekly','Weekly usage in litres',[500,460,480,440]),field('baseline','Comparison litres',500)]],
 ['DATA-02','Energy Diary','Data stories','Understand usage before trying to change it.','Separate usage-based cost from fixed charges using transparent arithmetic.',[field('daily','Daily usage in kWh',[3,4,2,5]),field('rate','Cost units per kWh',0.2)]],
 ['CARE-03','Story Keep','Community care','Memories deserve permission, not automatic sharing.','Count explicit permissions before assembling a proposed memory collection.',[field('shared','Permission per memory: 1 yes, 0 no',[1,0,1,0])]],
 ['CARE-04','Access Notes','Community care','Make uncertainty visible before a visit.','Separate unknown information from reported accessibility observations.',[field('flags','Observations: 0 unknown, 1 available, 2 unavailable',[1,0,2,1,0])]],
 ['DATA-03','Time Lens','Data stories','Let the median tell its side of the story.','Explore how an unusually long day changes an average.',[field('minutes','Daily minutes',[20,25,20,30,150])]],
 ['DATA-04','Every Voice','Data stories','Missing answers are not zero satisfaction.','Explore a survey distribution while keeping nonresponse visible.',[field('scores','Ratings 1–5; 0 means unanswered',[4,5,0,3,4,0])]],
 ['DATA-05','Small Steps','Data stories','A pattern to notice, not a score to chase.','Compare two parts of an activity sample without causal or health claims.',[field('minutes','Activity observations in minutes',[10,0,20,15,25,10])]],
 ['DATA-06','Near Enough','Data stories','Who spends longer reaching everyday places?','Compare two small journey-time samples without hiding their limitations.',[field('areaA','Area A journey minutes',[10,12,15]),field('areaB','Area B journey minutes',[20,25,30,40])]]
];
export const humanProjects=specs.map(([id,title,category,tagline,story,fields])=>({id,title,category,tagline,story,fields,fixture:Object.fromEntries(fields.map(f=>[f.key,f.value])),scope:'Working local prototype with invented sample data. No account, model call, external message or permanent storage.'}));
export function runHuman(id,input){if(!Object.hasOwn(humanModels,id))throw Error('Unknown project.');return humanModels[id](input);}
