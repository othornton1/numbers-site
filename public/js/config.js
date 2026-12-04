// Frontend config. Nothing in here is secret: real names, IDs, credentials and file paths live in .env on the server.
window.NS = window.NS || {};
// Everything is addressed relative to where this script lives, so the app works at / or under any prefix (e.g. mounted inside another site).
const NS_ROOT = (() => { try { return new URL('../', document.currentScript.src).pathname; } catch (e) { return '/'; } })();
NS.config = {
  mode: 'mock',            // set automatically: 'http' when the backend answers /api/config, otherwise 'mock' (or force with ?mock=1)
  apiBase: NS_ROOT + 'api',
  weekStartsOn: 1,         // 1 = Monday. CONFIRM with the reporting week.
  timeZone: 'America/Los_Angeles',
  loginUrl: NS_ROOT + 'login/',     // template-login page now; becomes the SSO redirect later
  logoutUrl: NS_ROOT + 'login/',
  // Metric order/labels as shown in the portal. formTitle is the form question title the value is read from
  // (matched by title, ignoring case/extra spaces, because question ids differ between zones).
  metrics: [
    { key: 'NPBT', label: 'NPBT', formTitle: 'New People Being Taught', hardMax: 40, softMax: 20 },
    { key: 'PM@S', label: 'PM@S', formTitle: 'People Being Taught Who Attend Sacrament Meeting', hardMax: 30, softMax: 15 },
    { key: 'RC@S', label: 'RC@S', formTitle: 'New Members Attending Sacrament Meeting', hardMax: 20, softMax: 10 },
    { key: 'MPLs', label: 'MPLs', formTitle: 'Lessons with a Member Participating', hardMax: 40, softMax: 20 },
    { key: 'OD',   label: 'OD',   formTitle: 'People with a Baptismal Date', hardMax: 15, softMax: 8, snapshot: true },  // snapshot: monthly = value on date at end of period, NOT a sum
    { key: 'B/C',  label: 'B/C',  formTitle: 'People Who Are Baptized and Confirmed', hardMax: 10, softMax: 5 }
  ],
  formQuestions: { zone: 'Pick your current Zone', area: 'Pick your current Teaching Area', ward: 'Pick your current Ward or Branch' }   // zone is only a fallback: the zone follows from the area/ward
};
