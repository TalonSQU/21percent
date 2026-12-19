const MAX=1e12;
const finite=(v,min,max)=>typeof v==='number'&&Number.isFinite(v)&&v>=min&&v<=max;
const safe=(condition)=>{if(!condition)throw new RangeError('Проверьте числа и допустимые диапазоны.');};
export function realReturn(capital,nominal,inflation){
 safe(finite(capital,0,MAX)&&finite(nominal,-100,100000)&&finite(inflation,-99.99,100000));
 const nominalValue=capital*(1+nominal/100), realValue=nominalValue/(1+inflation/100),rate=((1+nominal/100)/(1+inflation/100)-1)*100;
 return {nominalValue,realValue,rate,delta:realValue-capital};
}
export function reserveCalc(income,expenses,reserve,shock){
 safe(finite(income,0,MAX)&&finite(expenses,0.01,MAX)&&finite(reserve,0,MAX)&&finite(shock,0,MAX));
 const remaining=Math.max(0,reserve-shock),gap=Math.max(0,shock-reserve),surplus=income-expenses;
 return {before:reserve/expenses,months:remaining/expenses,remaining,gap,surplus,recovery:shock===0?0:surplus>0?shock/surplus:null};
}

export function compoundSavings(initial,monthly,annual,months){
 safe(finite(initial,0,1e8)&&finite(monthly,0,1e7)&&finite(annual,0,30)&&Number.isInteger(months)&&finite(months,1,360));
 const rate=Math.expm1(Math.log1p(annual/100)/12);
 let balance=initial;
 for(let month=0;month<months;month++)balance=balance*(1+rate)+monthly;
 const contributed=initial+monthly*months;
 return {balance,contributed,interest:Math.max(0,balance-contributed)};
}

// Nominal annual rate, equal monthly periods, no deposits or withdrawals.
export function compareDeposit(principal,annual,months){
 safe(finite(principal,0,1e8)&&finite(annual,0,30)&&Number.isInteger(months)&&finite(months,1,120));
 const r=annual/1200;
 const simpleInterest=principal*r*months;
 const capitalizedInterest=principal*Math.expm1(months*Math.log1p(r));
 return {simple:principal+simpleInterest,capitalized:principal+capitalizedInterest,simpleInterest,capitalizedInterest,extra:Math.max(0,capitalizedInterest-simpleInterest)};
}

// Fixed-rate annuity with payments at the end of equal monthly periods.
export function annuityLoan(principal,annual,months){
 safe(finite(principal,1,1e8)&&finite(annual,0,60)&&Number.isInteger(months)&&finite(months,1,360));
 const i=annual/1200;
 const payment=i===0?principal/months:principal*(i/-Math.expm1(-months*Math.log1p(i)));
 const total=i===0?principal:payment*months;
 const interest=Math.max(0,total-principal);
 const firstInterest=principal*i;
 return {payment,total,interest,firstInterest,firstPrincipal:Math.max(0,payment-firstInterest)};
}

// Exact decimal annual factor for whole-year zero-contribution boundary.
// Interpret the rate as its canonical decimal input, not its binary expansion.
function annualGoalReached(goalCents,initialCents,annual,years){
 const [mantissa,exponent='0']=String(annual).split('e');
 const [whole,fraction='']=mantissa.split('.');
 const scale=fraction.length-Number(exponent);
 let numerator=BigInt(whole+fraction),denominator=100n;
 if(scale>=0)denominator*=10n**BigInt(scale);
 else numerator*=10n**BigInt(-scale);
 const power=BigInt(years);
 return BigInt(initialCents)*(denominator+numerator)**power>=BigInt(goalCents)*denominator**power;
}

// Effective annual rate; contributions at month end, rounded up to kopecks.
export function financialGoal(goal,initial,annual,months){
 safe(finite(goal,.01,1e8)&&finite(initial,0,1e8)&&finite(annual,0,30)&&Number.isInteger(months)&&finite(months,1,360));
 // Keep input amounts and rounded contributions in integer kopecks.
 const goalCents=Math.round(goal*100),initialCents=Math.round(initial*100);
 safe(goal===goalCents/100&&initial===initialCents/100);
 const withoutCents=Math.ceil(Math.max(0,goalCents-initialCents)/months);
 const logMonthly=Math.log1p(annual/100)/12;
 const growth=Math.expm1(months*logMonthly),rate=Math.expm1(logMonthly);
 const factor=rate===0?months:growth/rate;
 const grownInitialCents=initialCents*(1+growth);
 let monthlyCents=rate===0?withoutCents:Math.min(withoutCents,Math.ceil(Math.max(0,(goalCents-grownInitialCents)/factor)));
 // At a whole-year boundary, compare exact rational values before rounding.
 if(months%12===0&&monthlyCents<=1){
  const reached=annualGoalReached(goalCents,initialCents,annual,months/12);
  monthlyCents=reached?0:Math.max(1,monthlyCents);
 }
 const monthly=monthlyCents/100,withoutInterest=withoutCents/100;
 const contributed=(initialCents+monthlyCents*months)/100,balance=Math.max(monthlyCents===0&&months%12===0?goalCents:0,grownInitialCents+monthlyCents*factor)/100;
 return {monthly,withoutInterest,contributed,balance,interest:Math.max(0,balance-contributed)};
}

// Compare two accumulation plans on a common time horizon; display deltas in kopecks.
export function compareSavingsScenarios(initial,months,monthlyA,annualA,monthlyB,annualB){
 // Reuse the same accumulation model for both alternatives.
 const roundScenario=(monthly,annual)=>{
  const result=compoundSavings(initial,monthly,annual,months);
  const own=Math.round(initial*100)+Math.round(monthly*100)*months;
  safe(initial===Math.round(initial*100)/100&&monthly===Math.round(monthly*100)/100);
  const balance=annual===0?own:Math.max(own,Math.round(result.balance*100));
  safe(Number.isSafeInteger(balance)&&Number.isSafeInteger(own));
  return {balance,contributed:own,interest:balance-own};
 };
 const a=roundScenario(monthlyA,annualA),b=roundScenario(monthlyB,annualB);
 const delta={balance:b.balance-a.balance,contributed:b.contributed-a.contributed,interest:b.interest-a.interest};
 const rubles=x=>Object.fromEntries(Object.entries(x).map(([k,v])=>[k,v/100]));
 return {a:rubles(a),b:rubles(b),delta:rubles(delta)};
}

// Compare rounded educational answers, not forecasts or user profiles.
export function checkExerciseAnswer(value,expected){
 const cents=n=>typeof n==='number'&&Number.isFinite(n)&&Math.abs(n)<=1e9&&n===Math.round(n*100)/100?Math.round(n*100):null;
 const actual=cents(value),target=cents(expected);
 return actual===null||target===null?null:actual===target;
}
