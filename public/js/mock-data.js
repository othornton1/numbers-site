// Template data for the mock backend. Names are placeholders, NOT the real structure
// (real zones/areas/stakes/wards live in private JSON on the server).
window.NS = window.NS || {};
NS.mock = {
  user: { email: 'zl.demo@example.org', name: 'Demo Zone Leader', zones: ['elk-grove'] },
  structure: {
    zones: [
      { id: 'elk-grove', name: 'Elk Grove', areas: [
        { name: 'Elk Grove 1', wards: ['Elk Grove 1st Ward'] },
        { name: 'Elk Grove 2', wards: ['Elk Grove 2nd Ward', 'Elk Grove 3rd Ward'] },
        { name: 'Laguna 1', wards: ['Laguna 1st Ward'] },
        { name: 'Franklin 1', wards: ['Franklin Ward'] },
        { name: 'Galt 1', wards: ['Galt 1st Ward', 'Galt 2nd Ward'] },
        { name: 'Sac 10th Central', wards: ['Sac 10th Ward'] }
      ] },
      { id: 'sac-north', name: 'Sacramento North', areas: [{ name: 'North 1', wards: ['North 1st Ward'] }] }
    ],
    stakes: [
      { id: 'elk-grove-stake', name: 'Elk Grove Stake', wards: ['Elk Grove 1st Ward', 'Elk Grove 2nd Ward', 'Elk Grove 3rd Ward', 'Laguna 1st Ward'] },
      { id: 'sac-stake', name: 'Sacramento Stake', wards: ['Sac 10th Ward', 'Franklin Ward', 'Galt 1st Ward', 'Galt 2nd Ward'] }
    ]
  },
  // A raw Google Form payload exactly as it arrives from PostgreSQL (submitted_at is rewritten at seed time).
  samplePayload: {
    answers: {
      '4355353': { title: 'Service Hours', value: '4' },
      '302167285': { title: 'Pre-planned Lessons', value: '4' },
      '342483364': { title: 'People Being Taught Who Attend Sacrament Meeting ', value: '1/2' },
      '592373031': { title: 'Lessons with a Member Participating ', value: '1/1' },
      '883281613': { title: 'Lessons with a Member Participating in person or over video-call', value: '4' },
      '986303836': { title: 'Pick your current Zone', value: 'Elk Grove' },
      '1267392486': { title: 'New Members Attending Sacrament Meeting ', value: '1/2' },
      '1388353322': { title: 'Do you have friend baptismal updates this week?', value: 'Yes' },
      '1652799249': { title: 'People Who Are Baptized and Confirmed ', value: '1/2' },
      '2075447845': { title: 'New People Being Taught', value: '100/0' },
      '2103900378': { title: 'People with a Baptismal Date', value: '1/2' },
      '2106437360': { title: 'Pick your current Teaching Area', value: 'Sac 10th Central' }
    },
    form_id: 'EXAMPLE_FORM_ID',
    form_type: 'weekly_numbers',
    response_id: 'EXAMPLE_RESPONSE_ID_0001',
    submitted_at: '2026-11-27T04:01:37.398Z'
  }
};
