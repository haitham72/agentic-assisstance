import type { Attachment, Category, CategorySummary, Person, RequestCard, RequestDetail, Role } from './types';

export const asOf = '2026-12-07';
export const categories: Category[] = ['cash', 'office', 'medical'];
export const categoryLabels = { cash: 'Cash', office: 'Office', medical: 'Medical' };
const portraits = ['/demo/abdullah.webp', '/demo/ali.webp', '/demo/george.webp', '/demo/abdul.webp'];

const identities = [
  ['P201', 'Abdullah Saleem Sheikh', 'عبدالله سليم الشيخ', 'AS', 'Accountant', 'Egypt'],
  ['P202', 'Ali Mohammad', 'علي محمد', 'AM', 'Driver', 'United Arab Emirates'],
  ['P203', 'George Fernandis', 'جورج فرنانديز', 'GF', 'Technician', 'India'],
  ['P204', 'Abdul Majeed', 'عبد المجيد', 'AM', 'Sales associate', 'Pakistan'],
  ['P205', 'Omar Al-Mansoori', 'عمر المنصوري', 'OM', 'Teacher', 'United Arab Emirates'],
  ['P015', 'Saeed Al Dhaheri', 'سعيد الظاهري', 'SD', 'Farmer', 'United Arab Emirates'],
  ['P016', 'Saeed Al Ketbi', 'سعيد الكتبي', 'SK', 'Driver', 'United Arab Emirates'],
  ['P017', 'Saeed Al Mazrouei', 'سعيد المزروعي', 'SM', 'Technician', 'United Arab Emirates'],
];
export const people: Person[] = identities.map(([person_reference, name_en, name_ar, initials, occupation, nationality], index) => ({
  person_reference, name_en, name_ar, initials, occupation, nationality,
  photo_url: portraits[index] ?? null,
  emirates_id_masked: `784-1990-••••${120 + index}-•`,
}));

const docs: Attachment[] = [
  { id: 'sample-support', url: '/demo/support.jpg', kind: 'supporting_document', caption: 'Supporting document' },
  { id: 'sample-record', url: '/demo/record.jpg', kind: 'supporting_document', caption: 'Supporting record' },
];

type Seed = [number, Category, number, RequestCard['status'], string, number?, boolean?];
const seeds: Seed[] = [
  [0, 'cash', 1000, 'pending', asOf],
  [1, 'medical', 0, 'approved', asOf],
  [2, 'office', 1500, 'on_hold', asOf],
  [3, 'cash', 2500, 'pending', asOf],
  [4, 'office', 1500, 'approved', asOf],
  [0, 'cash', 1000, 'pending', '2026-12-06', 0, true],
  [1, 'medical', 300, 'on_hold', '2026-12-06', 0, true],
  [2, 'office', 1500, 'pending', '2026-12-06', 0, true],
  [3, 'cash', 2500, 'pending', '2026-12-06'],
  [4, 'office', 1500, 'approved', '2026-12-06'],
  [5, 'cash', 3500, 'paid', '2026-12-06', 3000],
  [6, 'medical', 1300, 'paid', '2026-12-06', 1300],
  [7, 'cash', 1500, 'paid', '2026-12-06', 1500],
  [0, 'office', 500, 'approved', '2026-12-04'],
  [0, 'medical', 0, 'approved', '2026-12-03'],
  [0, 'cash', 1000, 'pending', '2026-12-01'],
  [0, 'cash', 1000, 'pending', '2026-11-20'],
  [0, 'cash', 5000, 'paid', '2026-11-10', 5000],
  [0, 'office', 3500, 'paid', '2026-10-11', 3500],
  [0, 'medical', 4000, 'paid', '2026-04-20', 4000],
  [5, 'office', 2200, 'paid', '2026-10-06', 2200],
  [5, 'medical', 800, 'paid', '2026-09-06', 800],
  [6, 'cash', 3250, 'paid', '2026-08-02', 3250],
  [7, 'office', 6000, 'paid', '2026-04-05', 6000],
];

const statuses = {
  pending: 'In Progress', on_hold: 'On Hold', approved: 'Approved',
  paid: 'Paid', rejected: 'Rejected', cancelled: 'Cancelled',
};

export function forRole<T extends RequestCard>(item: T, role: Role): T {
  return {
    ...item,
    status_label: item.status === 'pending' && role === 'approver' ? 'Pending' : statuses[item.status],
  };
}

export const details: RequestDetail[] = seeds.map(([personIndex, category, amount, status, created, paid = 0, noPhoto], index) => {
  const { occupation, nationality, emirates_id_masked, ...identity } = people[personIndex];
  const decided = status === 'approved' || status === 'paid';
  const attachments = index === 0 || status === 'paid' ? docs : [];
  const serial = String(24 - index).padStart(4, '0');
  const subcategory = category === 'cash' ? 'emergency' : category === 'office' ? 'employment' : 'medical_supplies';
  return {
    ...identity,
    photo_url: noPhoto ? null : identity.photo_url,
    id: `00000000-0000-4000-8000-${String(index + 1).padStart(12, '0')}`,
    reference: `AssistanceReq/${created.slice(0, 7).replace('-', '/')}/${serial}`,
    category, category_label: categoryLabels[category],
    amount_aed: paid || amount, status, status_label: statuses[status], created,
    attachments_count: attachments.length,
    subcategory, subcategory_label: index === 0 ? 'Cash Assistance - Emergency' : subcategory.replace('_', ' '),
    description: index === 0 ? 'Cash for family emergency' : `${categoryLabels[category]} assistance request`,
    story: null,
    requested_aed: amount,
    approved_aed: decided ? paid || amount : null,
    paid_aed: status === 'paid' ? paid : null,
    is_partial: status === 'paid' && paid < amount,
    created_by: 'Khalid Abdulla', decided_by: decided ? 'Hessa Al Nuaimi' : null,
    decided_date: decided ? created : null, paid_date: status === 'paid' ? created : null,
    payment_voucher: status === 'paid' ? `PV/${created.slice(0, 7).replace('-', '')}/${serial.slice(1)}` : null,
    attachments, precheck: null,
  };
});

export function cards(items: RequestDetail[], role: Role): RequestCard[] {
  return items.map(({ id, reference, person_reference, name_en, name_ar, photo_url, initials, category, category_label, amount_aed, status, status_label, created, attachments_count }) =>
    forRole({ id, reference, person_reference, name_en, name_ar, photo_url, initials, category, category_label, amount_aed, status, status_label, created, attachments_count }, role));
}

export function sumPaid(items: RequestDetail[]): number {
  return items.reduce((total, item) => total + (item.paid_aed ?? 0), 0);
}

export function byCategory(items: RequestDetail[]): CategorySummary[] {
  return categories.map(category => {
    const matching = items.filter(item => item.category === category);
    return { category, label: categoryLabels[category], count: matching.length, amount_aed: sumPaid(matching) };
  });
}
