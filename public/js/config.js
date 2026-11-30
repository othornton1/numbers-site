// Frontend config. Switch mode to 'http' once the backend exists.
window.NS = window.NS || {};
NS.config = {
  mode: 'mock',            // 'mock' = localStorage + template data | 'http' = real backend at apiBase
  apiBase: '/api',
  weekStartsOn: 1,         // 1 = Monday. CONFIRM with mission's reporting week.
  timeZone: 'America/Los_Angeles',
  loginUrl: '/auth/login', // SSO redirect (backend, TODO)
  logoutUrl: '/auth/logout',
  // Metric order/labels as shown in the portal. formQuestionId maps the Google Form payload.
  // CONFIRM these mappings (see TODO.md).
  metrics: [
    { key: 'NPBT', label: 'NPBT', formQuestionId: '2075447845', hardMax: 40, softMax: 20 },
    { key: 'PM@S', label: 'PM@S', formQuestionId: '342483364',  hardMax: 30, softMax: 15 },
    { key: 'RC@S', label: 'RC@S', formQuestionId: '1267392486', hardMax: 20, softMax: 10 },
    { key: 'MPLs', label: 'MPLs', formQuestionId: '592373031',  hardMax: 40, softMax: 20 },
    { key: 'OD',   label: 'OD',   formQuestionId: '2103900378', hardMax: 15, softMax: 8, snapshot: true },  // snapshot: monthly = value on date at end of period, NOT a sum
    { key: 'B/C',  label: 'B/C',  formQuestionId: '1652799249', hardMax: 10, softMax: 5 }
  ],
  formQuestions: { zone: '986303836', area: '2106437360' }
};
