// Internal offline adapter. Input must come from the trusted Python source
// checker; this process does not authenticate GitHub or authorize publication.
import {readFileSync} from 'node:fs';
import {refreshOutcomePublication} from './event_outcome_refresh.mjs';
try {
 const raw=readFileSync(0);
 if(raw.length>131072)throw Error('input bound');
 const input=JSON.parse(raw.toString('utf8'));
 const result=refreshOutcomePublication(input.draft,input.issue,input.config);
 process.stdout.write(JSON.stringify(result)+'\n');
}catch{
 console.error('OUTCOME_PREPARE_REFUSED');
 process.exitCode=1;
}
