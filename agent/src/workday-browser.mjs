import {mkdtemp,mkdir} from 'node:fs/promises';
import {join} from 'node:path';

// Old Chromium profiles can stall before the first page exists. Preserve the
// profile and retry once in a clean directory; never remove someone else's lock.
const PROFILE_IN_USE=/ProcessSingleton|profile.*in use|user data directory is already in use/i;
// Two queued roles at one employer share private/workday-profiles/<tenant>. The second launch must
// not crash the run (exit 1 parks it as "blocked"); it ends with the queue's retry marker instead,
// so the role goes to the back of the queue and runs once the other run has closed the profile.
export function workdayProfileBusy(error,tenant){
 return PROFILE_IN_USE.test(String(error?.message??error??''))
  ? `Site unavailable: the saved Workday browser profile for ${tenant} is in use by another application run. Nothing was filled or submitted; the queue will retry after a cooldown.`
  : null;
}
export async function openWorkdayBrowser(chromium,profilePath,{onEvent=()=>{},...options}={}) {
 onEvent('Opening the saved Workday browser profile');
 try{return await chromium.launchPersistentContext(profilePath,{...options,timeout:30000});}
 catch(error){
  if(PROFILE_IN_USE.test(error.message))throw error;
  if(!/timeout|timed out|failed to launch|target.*closed/i.test(error.message))throw error;
  onEvent('Saved Workday browser failed to start; retrying once with a clean profile');
  await mkdir(profilePath+'-recovery',{recursive:true,mode:0o700});
  const clean=await mkdtemp(join(profilePath+'-recovery','run-'));
  return chromium.launchPersistentContext(clean,{...options,timeout:30000});
 }
}
