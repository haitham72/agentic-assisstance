import type { Category, Language, RequestStatus, Role } from './api/types';

const arabic: Record<string, string> = {
  'Stop audio': 'إيقاف الصوت', 'Auto-read voice answers': 'قراءة الإجابات الصوتية تلقائياً',
  'Filter:': 'تصفية:', 'People': 'أشخاص',
  'Interpreted as:': 'التفسير:', 'Everyone': 'جميع المستفيدين', 'All time': 'كل الوقت',
  'Metric unavailable': 'المقياس غير متاح', 'Period unavailable': 'الفترة غير متاحة',
  'Home': 'الرئيسية', 'Assistance Requests': 'طلبات المساعدة', 'Beneficiaries': 'المستفيدون',
  'Beneficiary Profile': 'ملف المستفيد', 'Request Detail': 'تفاصيل الطلب', 'Request Details': 'بيانات الطلب',
  'Settings': 'الإعدادات', 'Assistant': 'المساعد', 'Khalid Abdulla': 'خالد عبدالله', 'Manager': 'المدير',
  'Total Assistance': 'إجمالي المساعدات', 'Total Assistance Amount': 'إجمالي مبلغ المساعدات',
  'Assistance Types': 'أنواع المساعدة', 'Filter Assistance Types': 'تصفية أنواع المساعدة',
  'Cash': 'نقدية', 'Office': 'مكتبية', 'Office Help': 'مساعدة مكتبية', 'Medical': 'طبية',
  'All': 'الكل', 'Add New': 'إضافة طلب', 'Today': 'اليوم', 'Yesterday': 'أمس', 'Latest': 'الأحدث',
  'In Progress': 'قيد المعالجة', 'On Hold': 'معلق', 'Pending': 'قيد الانتظار', 'Approved': 'معتمد',
  'Paid': 'مدفوع', 'Rejected': 'مرفوض', 'Cancelled': 'ملغى',
  'Search requests': 'البحث في الطلبات', 'Search beneficiaries': 'البحث عن مستفيد',
  'Search': 'بحث', 'Category': 'الفئة', 'All categories': 'جميع الفئات',
  'No matching requests.': 'لا توجد طلبات مطابقة.', 'No matching beneficiaries.': 'لا يوجد مستفيدون مطابقون.',
  'Show more': 'عرض المزيد', 'Loading…': 'جارٍ التحميل…', 'Try again': 'إعادة المحاولة',
  'The service is unavailable right now.': 'الخدمة غير متاحة حالياً.',
  'Back': 'رجوع', 'Notifications': 'الإشعارات', 'No notifications.': 'لا توجد إشعارات.',
  'Request creation is unavailable in this read-only demo.': 'إضافة الطلبات غير متاحة في هذا العرض المخصص للقراءة.',
  'Close': 'إغلاق', 'Date': 'التاريخ', 'All Time': 'كل الوقت', '7 days': '٧ أيام', '30 days': '٣٠ يوماً', '90 days': '٩٠ يوماً',
  'Requests': 'الطلبات', 'Status': 'الحالة', 'Sub Category': 'الفئة الفرعية',
  'Beneficiary': 'المستفيد', 'Assistance Type': 'نوع المساعدة', 'Description': 'الوصف',
  'Assistance Amount': 'مبلغ المساعدة', 'Payment Source': 'مصدر الدفع', 'Created on': 'تاريخ الإنشاء',
  'Request ID': 'رقم الطلب', 'Attachments': 'المرفقات', 'Supporting document': 'مستند داعم',
  'Supporting record': 'سجل داعم', 'No attachments.': 'لا توجد مرفقات.', 'Document unavailable.': 'المستند غير متاح.',
  'Previous document': 'المستند السابق', 'Next document': 'المستند التالي', 'Open original': 'فتح الملف الأصلي',
  'Additional details': 'بيانات إضافية', 'Requested amount': 'المبلغ المطلوب', 'Approved amount': 'المبلغ المعتمد',
  'Paid amount': 'المبلغ المدفوع', 'Partial approval': 'اعتماد جزئي', 'Created by': 'أنشأه',
  'Decided by': 'صاحب القرار', 'Decision date': 'تاريخ القرار', 'Paid date': 'تاريخ الدفع', 'Story': 'ملابسات الطلب',
  'Request unavailable.': 'الطلب غير متاح.', 'Beneficiary unavailable.': 'بيانات المستفيد غير متاحة.',
  'Yes': 'نعم', 'No': 'لا', 'Egypt': 'مصر', 'India': 'الهند', 'Pakistan': 'باكستان',
  'United Arab Emirates': 'الإمارات العربية المتحدة', 'Farmer': 'مزارع', 'Driver': 'سائق',
  'Technician': 'فني', 'Accountant': 'محاسب', 'Teacher': 'معلم', 'Sales associate': 'موظف مبيعات',
  'Role': 'الدور', 'Staff': 'موظف', 'Approver': 'معتمد', 'Language': 'اللغة',
  'Audio': 'الصوت', 'Speech-to-text': 'تحويل الكلام إلى نص', 'Local model': 'النموذج المحلي', 'Cloud model': 'النموذج السحابي',
  'New chat': 'محادثة جديدة', 'Refresh models': 'تحديث النماذج', 'Refresh backend status': 'تحديث حالة الخادم',
  'Checking backend': 'جارٍ فحص الخادم', 'Backend ready': 'الخادم جاهز',
  'Backend has limited availability': 'بعض خدمات الخادم غير متاحة', 'Backend unreachable': 'تعذّر الاتصال بالخادم',
  'Backend health unavailable': 'حالة الخادم غير متاحة',
  'Cloud model unavailable.': 'النموذج السحابي غير متاح.', 'Cloud model name unavailable.': 'اسم النموذج السحابي غير متاح.',
  'Voice transcript': 'النص المحوّل من الصوت', 'Follow-up questions': 'أسئلة متابعة', 'answered locally': 'أُجيب محلياً',
  'Show all': 'عرض الكل', 'Show less': 'عرض أقل', 'ms': 'مللي ثانية',
  'Local': 'محلي', 'Cloud': 'سحابي', 'Model': 'النموذج', 'Select a model': 'اختر نموذجاً',
  'No local models loaded.': 'لا توجد نماذج محلية محمّلة.',
  'Thinking mode': 'وضع التفكير', 'Instant': 'فوري', 'Medium': 'متوسط', 'High': 'عميق',
  'Ask about assistance': 'اسأل عن المساعدات', 'Ask about payments, requests, or a beneficiary.': 'اسأل عن المدفوعات أو الطلبات أو أحد المستفيدين.',
  'How many paid assistance requests did Saeed get this year?': 'كم طلب مساعدة مدفوع حصل عليه سعيد هذا العام؟',
  'Show paid assistance by category': 'اعرض المساعدات المدفوعة حسب الفئة',
  'Type a question': 'اكتب سؤالك', 'Send question': 'إرسال السؤال',
  'Open Assistant': 'فتح المساعد', 'Tap to talk': 'اضغط للتحدث', 'Tap to stop': 'اضغط للإيقاف',
  'Cancel recording': 'إلغاء التسجيل',
  'Listening': 'جارٍ الاستماع', 'Transcribing': 'جارٍ تحويل الصوت إلى نص', 'Thinking': 'جارٍ التفكير', 'Answer': 'الإجابة',
  'Replay answer': 'إعادة تشغيل الإجابة', 'Evidence': 'السجلات الداعمة', 'of': 'من', 'No results.': 'لا توجد نتائج.',
  'I couldn’t find a matching beneficiary.': 'لم أجد مستفيداً مطابقاً.',
  'I can’t answer that question with the available records.': 'لا أستطيع الإجابة عن هذا السؤال بالسجلات المتاحة.',
  'I couldn’t complete the request. Please try again.': 'تعذّر إكمال الطلب. يرجى المحاولة مرة أخرى.',
  'This server supports Instant only. Select Instant and try again.': 'يدعم هذا الخادم الوضع الفوري فقط. اختره ثم أعد المحاولة.',
  'Microphone access is unavailable. You can type your question below.': 'الميكروفون غير متاح. يمكنك كتابة سؤالك أدناه.',
  'No speech was detected. Please try again.': 'لم يُكتشف كلام. يرجى المحاولة مرة أخرى.',
  'The recording couldn’t be transcribed. You can type your question below.': 'تعذّر تحويل التسجيل إلى نص. يمكنك كتابة سؤالك أدناه.',
  'Synthetic data · invented people, not real cases': 'بيانات اصطناعية · أشخاص غير حقيقيين، وليست حالات واقعية',
  'This demo has reached its limit for today. Please try again tomorrow.': 'بلغ هذا العرض حدّه لهذا اليوم. يرجى المحاولة غداً.',
  'Too many requests. Please wait a minute and try again.': 'طلبات كثيرة. يرجى الانتظار دقيقة ثم المحاولة مرة أخرى.',
  'That recording is too long. Please record a shorter question.': 'التسجيل طويل جداً. يرجى تسجيل سؤال أقصر.',
  'Using sample data': 'بيانات تجريبية', 'Request record': 'سجل الطلب',
};

export function translator(lang: Language) {
  return (key: string) => lang === 'ar' ? arabic[key] ?? key : key;
}

export const categoryLabel: Record<Category, string> = { cash: 'Cash', office: 'Office', medical: 'Medical' };
export const categoryColor: Record<Category, string> = { cash: '#8a47ab', office: '#edb363', medical: '#559862' };
const statusLabels: Record<RequestStatus, string> = {
  pending: 'Pending', on_hold: 'On Hold', approved: 'Approved', paid: 'Paid', rejected: 'Rejected', cancelled: 'Cancelled',
};

export function statusLabel(status: RequestStatus, role: Role) {
  return status === 'pending' && role === 'staff' ? 'In Progress' : statusLabels[status];
}

export function number(value: number, lang: Language, digits = 0) {
  return new Intl.NumberFormat(lang === 'ar' ? 'ar-AE' : 'en-AE', {
    minimumFractionDigits: digits, maximumFractionDigits: digits || 2,
  }).format(value);
}

export function money(value: number | null, lang: Language, digits = 0) {
  if (value === null) return '—';
  const formatted = number(value, lang, digits);
  return lang === 'ar' ? `${formatted} د.إ` : `AED ${formatted}`;
}

export function localDate(value: string, lang: Language, options: Intl.DateTimeFormatOptions = {
  day: 'numeric', month: 'short', year: 'numeric',
}) {
  const date = new Date(value.length === 10 ? `${value}T12:00:00+04:00` : value);
  return Number.isNaN(+date) ? value : new Intl.DateTimeFormat(lang === 'ar' ? 'ar-AE' : 'en-GB', {
    timeZone: 'Asia/Dubai', ...options,
  }).format(date);
}

export function dubaiToday() {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Dubai', dateStyle: 'short' }).format(new Date());
}
