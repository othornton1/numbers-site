// Fake template data (browser mock mode AND the server's fake-data mode). Placeholder names only: the real
// structure comes from a private file on the server (see .env.example).
window.NS = window.NS || {};
NS.mock = {
  user: { email: 'demo.user@example.invalid', name: 'Demo Zone Leader', zones: ['demo-zone-a'] },
  structure: {
    zones: [
      { id: 'demo-zone-a', name: 'Demo Zone A', areas: [
        { name: 'Demo Area A1', wards: ['Demo Ward 1'] },
        { name: 'Demo Area A2', wards: ['Demo Ward 2', 'Demo Ward 3'] },
        { name: 'Demo Area A3', wards: ['Demo Ward 4', 'Demo Ward 3'] },
        { name: 'Demo Area A4', wards: ['Demo Ward 5'] },
        { name: 'Demo Area A5', wards: ['Demo Ward 6', 'Demo Ward 7'] },
        { name: 'Demo Area A6', wards: ['Demo Ward 8'] }
      ] },
      { id: 'demo-zone-b', name: 'Demo Zone B', areas: [{ name: 'Demo Area B1', wards: ['Demo Ward 9', 'Demo Ward 8'] }] }
    ],
    stakes: [
      { id: 'demo-stake-1', name: 'Demo Stake 1', wards: ['Demo Ward 1', 'Demo Ward 2', 'Demo Ward 3', 'Demo Ward 4'] },
      { id: 'demo-stake-2', name: 'Demo Stake 2', wards: ['Demo Ward 5', 'Demo Ward 6', 'Demo Ward 7', 'Demo Ward 8', 'Demo Ward 9'] }
    ]
  },
  // A fake raw form payload in the same shape as the real rows (ids/titles generic; values deliberately odd).
  samplePayload: {
    answers: {
      q1: { title: 'Service Hours', value: '4' },
      q2: { title: 'Pre-planned Lessons', value: '4' },
      q3: { title: 'People Being Taught Who Attend Sacrament Meeting ', value: '1/2' },
      q4: { title: 'Lessons with a Member Participating ', value: '1/1' },
      q5: { title: 'Lessons with a Member Participating in person or over video-call', value: '4' },
      q6: { title: 'Pick your current Zone', value: 'Demo Zone A' },
      q7: { title: 'New Members Attending Sacrament Meeting ', value: '1/2' },
      q8: { title: 'Do you have friend baptismal updates this week?', value: 'Yes' },
      q9: { title: 'People Who Are Baptized and Confirmed ', value: '1/2' },
      q10: { title: 'New People Being Taught', value: '100/0' },
      q11: { title: 'People with a Baptismal Date', value: '1/2' },
      q12: { title: 'Pick your current Teaching Area', value: 'Demo Area A3' },
      q13: { title: 'Pick your current Ward or Branch', value: 'Demo Ward 4' }
    },
    form_id: 'EXAMPLE_FORM_ID', form_type: 'weekly_numbers', response_id: 'EXAMPLE_RESPONSE_ID_0001', submitted_at: '2026-11-27T04:01:37.398Z'
  }
};
