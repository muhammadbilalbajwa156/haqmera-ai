import React, { useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, Image, Linking, Platform, Pressable, ScrollView, StyleSheet, TextInput, View } from "react-native";
import Svg, { Path } from "react-native-svg";
import { Brand } from "./screens";
import * as DocumentPicker from "expo-document-picker";
import { File as CacheFile, Paths } from "expo-file-system";
import * as Sharing from "expo-sharing";
import { LinearGradient } from "expo-linear-gradient";
import { formatDate, translate, useLocale } from "./locale";
import { caseIssueKey, extraUr, occupationLabel, placeLabel } from "./copy";
import { arabicFont, Icon, Label, type IconName } from "./ui";
import { arrangements, employmentTypes, useMoneyCopy } from "./panels";
import { ApiError, newIdempotencyKey } from "./api/client";
import * as data from "./api/cases";

// Phase 8 cases copy. New Urdu and Shahmukhi Punjabi strings need native-speaker review.
const copy: Record<string, readonly [string, string]> = {
  // Native review is pending for the Urdu and Shahmukhi audit corrections.
  "District Labour Office": ["ضلعی لیبر دفتر", "ضلعی لیبر دفتر"],
  "Punjab Labour Department": ["محکمۂ محنت پنجاب", "پنجاب دا محکمۂ محنت"],
  "Worker submits the complaint directly.": ["کارکن خود شکایت جمع کراتا ہے۔", "مزدور آپے شکایت جمع کراندا اے۔"],
  "Open the portal": ["پورٹل کھولیں", "پورٹل کھولو"],
  "Verified offices in your district.": ["آپ کے ضلع میں تصدیق شدہ دفاتر۔", "تہاڈے ضلع وچ تصدیق شدہ دفتر۔"],
  "Choose a district to find nearby offices.": ["قریبی دفاتر تلاش کرنے کے لیے ضلع منتخب کریں۔", "نیڑے دے دفتر لبھن لئی ضلع چنو۔"],
  "Map routes are unavailable.": ["راستوں کی معلومات دستیاب نہیں۔", "راہواں دی جانکاری دستیاب نئیں۔"],
  // Restored design copy (Cases, Maps and the Complaint & Evidence Centre).
  "Active & Resolved Cases": ["فعال اور حل شدہ کیس", "چلدے تے حل ہوئے کیس"],
  "HaqMera Reference Numbers": ["حق میرا حوالہ نمبر", "حق میرا حوالہ نمبر"],
  "Official Complaint References": ["سرکاری شکایت کے حوالہ نمبر", "سرکاری شکایت دے حوالہ نمبر"],
  "Complaint Progress Timeline": ["شکایت کی پیش رفت", "شکایت دی پیش رفت"],
  "Follow-up Reminders": ["یاد دہانیاں", "یاد دہانیاں"],
  "Resolved": ["حل شدہ", "حل ہو گیا"], "In Progress": ["جاری", "چل ریا اے"], "Action Required": ["کارروائی درکار", "کارروائی چاہیدی"],
  "Draft": ["مسودہ", "مسودہ"], "Closed": ["بند", "بند"],
  "Complaint Progress": ["شکایت کی پیش رفت", "شکایت دی پیش رفت"], "Case Opened": ["کیس کھلا", "کیس کھلیا"],
  "Under Review": ["زیرِ جائزہ", "پڑتال وچ"], "Action Pending": ["کارروائی باقی", "کارروائی باقی"],
  "Awaiting Resolution": ["حل کا انتظار", "حل دی اڈیک"], "Not recorded": ["درج نہیں", "درج نئیں"],
  "Open Case": ["نیا کیس", "نواں کیس"], "Add Evidence": ["ثبوت شامل کریں", "ثبوت پاؤ"],
  "Add Official Reference": ["سرکاری حوالہ شامل کریں", "سرکاری حوالہ پاؤ"], "Prepare Follow-up": ["یاد دہانی تیار کریں", "یاد دہانی تیار کرو"],
  "Download Case Report": ["کیس رپورٹ ڈاؤن لوڈ کریں", "کیس رپورٹ ڈاؤن لوڈ کرو"],
  "Keep your case details, evidence and references together and plan timely follow-ups.": ["کیس کی تفصیل، ثبوت اور حوالہ نمبر ایک جگہ رکھیں اور بروقت یاد دہانی کریں۔", "کیس دی تفصیل، ثبوت تے حوالہ نمبر اک تھاں رکھو تے ویلے سر یاد دہانی کرو۔"],
  "Status shows only what was recorded in your case.": ["حالت صرف وہی دکھاتی ہے جو آپ کے کیس میں درج ہے۔", "حالت صرف اوہی وکھاندی اے جو تہاڈے کیس وچ درج اے۔"],
  "Nearby Labour Offices": ["قریبی محنت کے دفاتر", "نیڑے محنت دے دفتر"], "Legal Aid Centres": ["قانونی امداد کے مراکز", "قانونی مدد دے مرکز"],
  "Worker Assistance Centres": ["کارکنوں کی مدد کے مراکز", "مزدوراں دی مدد دے مرکز"],
  "Destination Details & Routes": ["منزل کی تفصیل اور راستے", "منزل دی تفصیل تے راہ"],
  "Illustrative map": ["نقشے کی مثال", "نقشے دی مثال"], "View on Map": ["نقشے پر دیکھیں", "نقشے تے ویکھو"],
  "Speak Destination": ["منزل بول کر بتائیں", "منزل بول کے دسو"], "Use My Location": ["میرا مقام استعمال کریں", "میرا ٹکانا ورتو"],
  "Get Directions": ["راستہ معلوم کریں", "راہ لبھو"], "Listen to Directions": ["پتا سنیں", "پتہ سنو"],
  "Change language": ["زبان تبدیل کریں", "بولی بدلو"], "Call Office": ["دفتر کو فون کریں", "دفتر نوں فون کرو"],
  "Opening hours not verified": ["اوقاتِ کار کی تصدیق نہیں ہوئی", "کم دے ویلے دی تصدیق نئیں ہوئی"],
  "Phone number not verified": ["فون نمبر کی تصدیق نہیں ہوئی", "فون نمبر دی تصدیق نئیں ہوئی"],
  "Choose district": ["ضلع منتخب کریں", "ضلع چنو"], "Your district": ["آپ کا ضلع", "تہاڈا ضلع"],
  "No verified office found": ["کوئی تصدیق شدہ دفتر نہیں ملا", "کوئی تصدیق شدہ دفتر نئیں لبھیا"],
  "Verified": ["تصدیق شدہ", "تصدیق شدہ"], "Search destination": ["منزل تلاش کریں", "منزل لبھو"],
  "Other verified destinations": ["دیگر تصدیق شدہ مقامات", "ہور تصدیق شدہ تھاواں"],
  "Upload evidence, prepare complaints and find official portals.": ["ثبوت اپ لوڈ کریں، شکایت تیار کریں اور سرکاری پورٹل تلاش کریں۔", "ثبوت اپ لوڈ کرو، شکایت تیار کرو تے سرکاری پورٹل لبھو۔"],
  "Your evidence stays private until you choose to use it.": ["آپ کے ثبوت اس وقت تک نجی رہتے ہیں جب تک آپ انہیں استعمال نہ کریں۔", "تہاڈے ثبوت تد تک نجی رہندے نیں جد تک تسیں اوہناں نوں نہ ورتو۔"],
  "Add the worker and employer names before approval.": ["منظوری سے پہلے کارکن اور آجر کے نام لکھیں۔", "منظوری توں پہلاں مزدور تے کم دین والے دا ناں لکھو۔"],
  "Complaint & Evidence Centre": ["شکایت اور ثبوت کا مرکز", "شکایت تے ثبوت دا مرکز"],
  "My Cases": ["میرے کیس", "میرے کیس"], "HaqMera Maps": ["حق میرا نقشہ", "حق میرا نقشہ"],
  "Track your complaints, references and case progress in one place.": ["اپنی شکایات، حوالہ نمبر اور کیس کی پیش رفت دیکھیں۔", "اپنیاں شکایتاں، حوالہ نمبر تے کیس دی پیش رفت ویکھو۔"],
  "Find labour offices, legal aid centres and worker assistance services.": ["محنت کے دفاتر، قانونی امداد اور کارکنوں کی مدد تلاش کریں۔", "محنت دے دفتر، قانونی مدد تے مزدوراں دی مدد لبھو۔"],
  "Go back": ["واپس جائیں", "پچھے جاؤ"], "Notifications": ["اطلاعات", "اطلاعات"],
  "Evidence vault": ["ثبوت کی تجوری", "ثبوت دی تجوری"], "Prepare complaint": ["شکایت تیار کریں", "شکایت تیار کرو"],
  "Saved complaints": ["محفوظ شکایات", "سانبھیاں شکایتاں"], "Official portals": ["سرکاری پورٹل", "سرکاری پورٹل"],
  "Loading…": ["لوڈ ہو رہا ہے…", "لوڈ ہو ریا اے…"], "Retry": ["دوبارہ کوشش کریں", "فیر کوشش کرو"],
  "Refresh": ["تازہ کریں", "تازہ کرو"], "Cancel": ["منسوخ کریں", "رد کرو"], "Close": ["بند کریں", "بند کرو"],
  "Service unavailable. Try again.": ["سروس دستیاب نہیں۔ دوبارہ کوشش کریں۔", "سہولت دستیاب نئیں۔ فیر کوشش کرو۔"],
  "Connection interrupted. Check the current state before trying again.": ["رابطہ منقطع ہوا۔ دوبارہ کوشش سے پہلے موجودہ حالت دیکھیں۔", "رابطہ ٹٹ گیا۔ فیر کوشش توں پہلاں ہن دی حالت ویکھو۔"],
  "Sign in again to continue.": ["آگے بڑھنے کے لیے دوبارہ سائن ان کریں۔", "اگے ودھن لئی فیر سائن ان کرو۔"],
  "This item is unavailable.": ["یہ چیز دستیاب نہیں ہے۔", "ایہ چیز دستیاب نئیں اے۔"],
  "This action is unavailable for your account.": ["یہ عمل آپ کے اکاؤنٹ میں دستیاب نہیں۔", "ایہ کم تہاڈے کھاتے لئی دستیاب نئیں۔"],
  "This has changed. Reload and review the latest details.": ["تفصیلات بدل گئی ہیں۔ تازہ تفصیلات دوبارہ دیکھیں۔", "تفصیلاں بدل گئیاں نیں۔ تازہ تفصیلاں فیر ویکھو۔"],
  "Check the details and try again.": ["تفصیلات دیکھ کر دوبارہ کوشش کریں۔", "تفصیلاں ویکھ کے فیر کوشش کرو۔"],
  "Too many requests. Wait before trying again.": ["درخواستیں زیادہ ہیں۔ دوبارہ کوشش سے پہلے انتظار کریں۔", "درخواستاں ودھ نیں۔ فیر کوشش توں پہلاں اڈیکو۔"],
  "Allow evidence and wage records to be saved for your investigations and cases.": ["تفتیش اور کیس کے لیے ثبوت اور اجرت کا ریکارڈ محفوظ کرنے کی اجازت دیں۔", "پڑتال تے کیس لئی ثبوت تے اجرت دا ریکارڈ سانبھن دی اجازت دیو۔"],
  "Allow wage and evidence storage": ["اجرت اور ثبوت محفوظ کرنے کی اجازت دیں", "اجرت تے ثبوت سانبھن دی اجازت دیو"],
  "Choose evidence file": ["ثبوت کی فائل منتخب کریں", "ثبوت دی فائل چنو"], "Selected file": ["منتخب فائل", "چنی ہوئی فائل"],
  "File title (optional)": ["فائل کا عنوان (اختیاری)", "فائل دا ناں (مرضی نال)"],
  "JPEG, PNG, WebP, PDF, text, MP3, M4A, Ogg or WAV. Maximum 20 MiB.": ["JPEG، PNG، WebP، PDF، متن، MP3، M4A، Ogg یا WAV۔ زیادہ سے زیادہ 20 MiB۔", "JPEG، PNG، WebP، PDF، لکھت، MP3، M4A، Ogg یا WAV۔ ودھ توں ودھ 20 MiB۔"],
  "This file type or size is unsupported.": ["فائل کی قسم یا حجم قابل قبول نہیں۔", "ایس فائل دی قسم یا حجم منظور نئیں۔"],
  "Upload evidence": ["ثبوت اپ لوڈ کریں", "ثبوت اپ لوڈ کرو"], "Uploading…": ["اپ لوڈ جاری ہے…", "اپ لوڈ ہو ریا اے…"],
  "Upload cancelled. Retry to check whether the server received the file.": ["اپ لوڈ روک دیا گیا۔ دوبارہ کوشش سے معلوم کریں کہ فائل سرور تک پہنچی یا نہیں۔", "اپ لوڈ روک دتا۔ فیر کوشش کرو تے ویکھو فائل سرور تک پُجی سی یا نئیں۔"],
  "Open temporary download": ["عارضی ڈاؤن لوڈ کھولیں", "عارضی ڈاؤن لوڈ کھولو"],
  "No evidence yet.": ["ابھی کوئی ثبوت نہیں۔", "ہلے کوئی ثبوت نئیں۔"],
  "Load more evidence": ["مزید ثبوت دیکھیں", "ہور ثبوت ویکھو"], "Download evidence": ["ثبوت ڈاؤن لوڈ کریں", "ثبوت ڈاؤن لوڈ کرو"],
  "Evidence details": ["ثبوت کی تفصیلات", "ثبوت دیاں تفصیلاں"], "Media type": ["فائل کی قسم", "فائل دی قسم"],
  "Size in bytes": ["حجم (بائٹس)", "حجم (بائٹس)"], "Scan status": ["اسکین کی حالت", "سکین دی حالت"],
  "Retention date": ["محفوظ رکھنے کی تاریخ", "سانبھ کے رکھن دی تاریخ"], "No date recorded": ["کوئی تاریخ درج نہیں", "کوئی تاریخ درج نئیں"],
  "not_scanned": ["اسکین نہیں ہوا", "سکین نئیں ہویا"], clean: ["اسکین میں صاف", "سکین وچ صاف"], infected: ["متاثرہ فائل", "متاثر فائل"],
  "Analyse evidence": ["ثبوت کا تجزیہ کریں", "ثبوت دا تجزیہ کرو"], "Extraction review": ["اخذ شدہ معلومات کا جائزہ", "کڈھی معلومات دی پڑتال"],
  "Open extraction": ["اخذ شدہ معلومات کھولیں", "کڈھی معلومات کھولو"], "No fields were extracted.": ["کوئی معلومات اخذ نہیں ہوئیں۔", "کوئی معلومات نئیں کڈھیاں گئیاں۔"],
  "Analysis failed.": ["تجزیہ ناکام رہا۔", "تجزیہ کامیاب نئیں ہویا۔"],
  "A readable document does not prove that it is authentic.": ["دستاویز کا پڑھا جانا اس کی اصلیت کا ثبوت نہیں۔", "دستاویز پڑھی جان نال اوہدی اصلیت ثابت نئیں ہوندی۔"],
  "Unreadable": ["ناقابلِ مطالعہ", "پڑھی نئیں جاندی"], "Corrected value": ["درست قدر", "درست قدر"],
  "Save field decisions": ["فیصلے محفوظ کریں", "فیصلے سانبھو"], "Save correction": ["درستی محفوظ کریں", "درستی سانبھو"],
  "No value recorded": ["کوئی قدر درج نہیں", "کوئی قدر درج نئیں"],
  proposed: ["جائزہ باقی", "پڑتال باقی"], confirmed: ["تصدیق شدہ", "تصدیق شدہ"], corrected: ["درست کیا گیا", "درست کیتا"], rejected: ["مسترد", "رد"],
  "Confirm": ["تصدیق کریں", "تصدیق کرو"], "Correct": ["درست کریں", "ٹھیک کرو"], "Reject": ["مسترد کریں", "رد کرو"],
  high: ["زیادہ", "ودھ"], medium: ["درمیانہ", "درمیانا"], low: ["کم", "گھٹ"],
  salary_receipt: ["تنخواہ کی رسید", "تنخواہ دی رسید"], bank_transfer: ["بینک منتقلی", "بینک منتقلی"], employment_contract: ["ملازمت کا معاہدہ", "نوکری دا معاہدہ"],
  conversation: ["گفتگو", "گلبات"], photo: ["تصویر", "تصویر"], audio_statement: ["آڈیو بیان", "آڈیو بیان"], document: ["دستاویز", "دستاویز"], other: ["دیگر", "ہور"],
  "Remove case": ["کیس ہٹائیں", "کیس ہٹاؤ"], "Delete case": ["کیس حذف کریں", "کیس مٹاؤ"],
  "Remove this case from My Cases?": ["یہ کیس میرے کیسوں سے ہٹائیں؟", "ایہ کیس میرے کیساں توں ہٹائیے؟"],
  "Category": ["زمرہ", "قسم"], "Issue": ["مسئلہ", "مسئلہ"], "Jurisdiction": ["دائرۂ اختیار", "دائرہ اختیار"], "Any jurisdiction": ["تمام دائرہ ہائے اختیار", "سارے دائرہ اختیار"],
  unpaid_wages: ["بقایا اجرت", "بقایا اجرت"], underpayment: ["کم ادائیگی", "گھٹ ادائیگی"], unfair_deductions: ["ناجائز کٹوتی", "ناجائز کٹوتی"],
  overtime_unpaid: ["اوور ٹائم ادا نہیں ہوا", "اوور ٹائم ادا نئیں ہویا"], below_minimum_wage: ["کم از کم اجرت سے کم", "گھٹ توں گھٹ اجرت توں گھٹ"],
  unsafe_conditions: ["غیر محفوظ حالات", "غیر محفوظ حالات"], harassment: ["ہراسانی", "ہراسانی"], wrongful_termination: ["ناجائز برطرفی", "ناجائز برطرفی"],
  wages: ["اجرت", "اجرت"], social_security: ["سوشل سکیورٹی", "سوشل سکیورٹی"], government_service: ["سرکاری خدمت", "سرکاری خدمت"],
  punjab: ["پنجاب", "پنجاب"], sindh: ["سندھ", "سندھ"], khyber_pakhtunkhwa: ["خیبر پختونخوا", "خیبر پختونخوا"], balochistan: ["بلوچستان", "بلوچستان"],
  islamabad: ["اسلام آباد", "اسلام آباد"], gilgit_baltistan: ["گلگت بلتستان", "گلگت بلتستان"], azad_kashmir: ["آزاد کشمیر", "آزاد کشمیر"], federal: ["وفاقی", "وفاقی"],
  "Start date (YYYY-MM-DD)": ["ابتدائی تاریخ (YYYY-MM-DD)", "شروع دی تاریخ (YYYY-MM-DD)"],
  "End date (YYYY-MM-DD)": ["آخری تاریخ (YYYY-MM-DD)", "آخری تاریخ (YYYY-MM-DD)"],
  "Your account of what happened": ["آپ کا بیان", "تہاڈا بیان"],
  "Use the main job": ["بنیادی ملازمت استعمال کریں", "بنیادی نوکری ورتو"], "Job": ["ملازمت", "نوکری"],
  "Link evidence": ["ثبوت جوڑیں", "ثبوت جوڑو"], "Use evidence already linked to wage records when none is selected.": ["اگر کوئی ثبوت منتخب نہ ہو تو اجرت کے ریکارڈ سے جڑے ثبوت استعمال ہوں گے۔", "جے کوئی ثبوت نئیں چُنیا تے اجرت دے ریکارڈ نال جڑیا ثبوت ورتیا جاوے گا۔"],
  "Investigate": ["تفتیش کریں", "پڑتال کرو"], "Investigation findings": ["تفتیش کے نتائج", "پڑتال دے نتیجے"],
  "Confirmed findings": ["تصدیق شدہ نتائج", "تصدیق شدہ نتیجے"], "Reported or unverified": ["بیان کردہ یا غیر تصدیق شدہ", "دسے ہوئے یا غیر تصدیق شدہ"],
  "Calculations": ["حساب", "حساب"], "Outstanding amount (PKR)": ["بقایا رقم (PKR)", "بقایا رقم (PKR)"],
  "Outstanding amount is unavailable for this period.": ["اس مدت کی بقایا رقم دستیاب نہیں۔", "ایس مدت دی بقایا رقم دستیاب نئیں۔"],
  "Legal references": ["قانونی حوالے", "قانونی حوالے"], "No verified legal references returned.": ["کوئی تصدیق شدہ قانونی حوالہ دستیاب نہیں۔", "کوئی تصدیق شدہ قانونی حوالہ دستیاب نئیں۔"],
  "Missing evidence": ["درکار ثبوت", "لوڑ والے ثبوت"], "Uncertainties": ["غیر یقینی معلومات", "غیر یقینی معلومات"],
  "Next steps": ["اگلے اقدامات", "اگلے قدم"], "Assessment concerns": ["جائزے کے خدشات", "پڑتال دے خدشے"],
  "Source": ["ماخذ", "ذریعہ"], "Verified on": ["تصدیق کی تاریخ", "تصدیق دی تاریخ"], "Effective date": ["لاگو ہونے کی تاریخ", "لاگو ہون دی تاریخ"],
  "PDF language": ["پی ڈی ایف کی زبان", "پی ڈی ایف دی بولی"], "English": ["انگریزی", "انگریزی"], "Urdu": ["اردو", "اردو"],
  "Use suggested authority": ["تجویز کردہ ادارہ استعمال کریں", "دسیا ہویا ادارہ ورتو"],
  "Generate draft": ["مسودہ بنائیں", "مسودہ بناؤ"], "No saved complaints yet.": ["ابھی کوئی شکایت محفوظ نہیں۔", "ہلے کوئی شکایت سانبھی نئیں۔"],
  "Current complaint": ["موجودہ شکایت", "ہن دی شکایت"], "Complaint version": ["شکایت کا ورژن", "شکایت دا ورژن"], "Draft content": ["مسودے کا متن", "مسودے دی لکھت"],
  "Worker name": ["کارکن کا نام", "مزدور دا ناں"], "Worker contact": ["کارکن کا رابطہ", "مزدور دا رابطہ"],
  "Employer name": ["آجر کا نام", "مالک دا ناں"], "Employer address": ["آجر کا پتہ", "مالک دا پتا"],
  "Description": ["تفصیل", "تفصیل"], "Requested resolution": ["مطلوبہ حل", "منگیا حل"], "Employment summary": ["ملازمت کا خلاصہ", "نوکری دا خلاصہ"],
  "Relevant dates": ["متعلقہ تاریخیں", "متعلقہ تاریخاں"], "Payment history": ["ادائیگی کی تفصیل", "ادائیگی دی تفصیل"],
  "Edit draft": ["مسودہ بدلیں", "مسودہ بدلو"], "Save edits": ["تبدیلیاں محفوظ کریں", "بدلاں سانبھو"],
  "Review this version": ["اس ورژن کا جائزہ لیں", "ایس ورژن دی پڑتال کرو"], "I approve this exact version": ["میں اسی ورژن کی منظوری دیتا ہوں", "میں ایس ورژن نوں منظور کرنا واں"],
  "Download complaint PDF": ["شکایت کی پی ڈی ایف ڈاؤن لوڈ کریں", "شکایت دی پی ڈی ایف ڈاؤن لوڈ کرو"],
  "Read explanation": ["وضاحت پڑھیں", "وضاحت پڑھو"], "Explanation": ["وضاحت", "وضاحت"],
  "Verified authority": ["تصدیق شدہ ادارہ", "تصدیق شدہ ادارہ"], "Verified contacts": ["تصدیق شدہ رابطے", "تصدیق شدہ رابطے"],
  "No verified portal is available for this complaint.": ["اس شکایت کے لیے کوئی تصدیق شدہ پورٹل دستیاب نہیں۔", "ایس شکایت لئی کوئی تصدیق شدہ پورٹل دستیاب نئیں۔"],
  "No verified destinations match this search.": ["اس تلاش سے کوئی تصدیق شدہ ادارہ نہیں ملا۔", "ایس کھوج نال کوئی تصدیق شدہ ادارہ نئیں لبھیا۔"],
  "Open official portal": ["سرکاری پورٹل کھولیں", "سرکاری پورٹل کھولو"],
  "I opened the portal": ["میں نے پورٹل کھولا", "میں پورٹل کھولیا"],
  "Submit the complaint yourself on the official portal. Share documents there only if you choose.": ["سرکاری پورٹل پر شکایت خود جمع کریں۔ صرف اپنی مرضی سے وہاں دستاویزات دیں۔", "سرکاری پورٹل تے شکایت آپ جمع کرو۔ اوتھے کاغذ اپنی مرضی نال دیو۔"],
  "I submitted the complaint myself": ["میں نے شکایت خود جمع کرائی", "میں شکایت آپ جمع کرائی"],
  "Official reference": ["سرکاری حوالہ نمبر", "سرکاری حوالہ نمبر"], "Save official reference": ["سرکاری حوالہ محفوظ کریں", "سرکاری حوالہ سانبھو"],
  "No official reference recorded": ["کوئی سرکاری حوالہ درج نہیں", "کوئی سرکاری حوالہ درج نئیں"],
  "Case reference": ["کیس حوالہ", "کیس حوالہ"], "Open linked complaint": ["متعلقہ شکایت کھولیں", "جڑی شکایت کھولو"],
  draft: ["مسودہ", "مسودہ"], awaiting_review: ["جائزے کا انتظار", "پڑتال دی اڈیک"], approved: ["منظور", "منظور"],
  portal_opened: ["پورٹل کھولنے کا اندراج", "پورٹل کھولن دا اندراج"], handoff_attempted: ["رابطے کی کوشش درج", "رابطے دی کوشش درج"],
  submission_confirmed: ["جمع کرانے کی تصدیق", "جمع کراؤن دی تصدیق"], reference_received: ["حوالہ موصول", "حوالہ ملیا"],
  under_review: ["زیرِ جائزہ", "پڑتال وچ"], not_submitted: ["جمع نہیں ہوئی", "جمع نئیں ہوئی"],
  active: ["فعال", "چلدے"], resolved: ["حل شدہ", "حل ہو گئے"], closed: ["بند", "بند"], open: ["کھلا", "کھلا"],
  awaiting_user: ["کارکن کے جواب کا انتظار", "تہاڈے جواب دی اڈیک"], waiting_authority: ["ادارے کے جواب کا انتظار", "ادارے دے جواب دی اڈیک"],
  "No cases in this view.": ["اس فہرست میں کوئی کیس نہیں۔", "ایس فہرست وچ کوئی کیس نئیں۔"],
  "Case details": ["کیس کی تفصیل", "کیس دی تفصیل"], "Internal status": ["اندرونی حالت", "اندرلی حالت"],
  "Reported external status": ["ادارے کی درج شدہ حالت", "ادارے دی درج حالت"], "Reported by": ["اطلاع کا ذریعہ", "خبر دا ذریعہ"],
  none: ["کوئی رپورٹ نہیں", "کوئی رپورٹ نئیں"], user: ["کارکن", "مزدور"], system: ["نظام", "نظام"], integration: ["منسلک سروس", "جڑی سہولت"],
  "Case timeline": ["کیس کی روداد", "کیس دی روداد"], "No timeline entries yet.": ["ابھی کوئی اندراج نہیں۔", "ہلے کوئی اندراج نئیں۔"],
  "Case evidence": ["کیس کے ثبوت", "کیس دے ثبوت"], "Attach selected evidence": ["منتخب ثبوت جوڑیں", "چنیا ثبوت جوڑو"],
  "No attached evidence.": ["کوئی ثبوت منسلک نہیں۔", "کوئی ثبوت نال نئیں جڑیا۔"],
  "Notes and follow-up": ["نوٹ اور یاد دہانی", "نوٹ تے یاد دہانی"], "Case note": ["کیس کا نوٹ", "کیس دا نوٹ"],
  "Follow-up date (YYYY-MM-DD)": ["یاد دہانی کی تاریخ (YYYY-MM-DD)", "یاد دہانی دی تاریخ (YYYY-MM-DD)"],
  "Next follow-up": ["اگلی یاد دہانی", "اگلی یاد دہانی"], "Documents were requested": ["دستاویزات طلب کی گئیں", "کاغذ منگے گئے"],
  "Save note or follow-up": ["نوٹ یا یاد دہانی محفوظ کریں", "نوٹ یا یاد دہانی سانبھو"],
  "Resolution": ["حل", "حل"], "Resolution details": ["حل کی تفصیلات", "حل دیاں تفصیلاں"], "Save internal status": ["اندرونی حالت محفوظ کریں", "اندرلی حالت سانبھو"],
  "Authority update": ["ادارے کی تازہ اطلاع", "ادارے دی تازہ خبر"], "Authority update note": ["ادارے کی اطلاع کا نوٹ", "ادارے دی خبر دا نوٹ"],
  "Record authority update": ["ادارے کی اطلاع درج کریں", "ادارے دی خبر درج کرو"], "Download case report": ["کیس رپورٹ ڈاؤن لوڈ کریں", "کیس رپورٹ ڈاؤن لوڈ کرو"],
  created: ["کیس بنایا گیا", "کیس بنایا گیا"], complaint_version_changed: ["شکایت کا ورژن بدلا", "شکایت دا ورژن بدلیا"],
  evidence_attached: ["ثبوت منسلک ہوا", "ثبوت جڑیا"], note_added: ["نوٹ شامل ہوا", "نوٹ شامل ہویا"],
  status_changed: ["کیس کی حالت بدلی", "کیس دی حالت بدلی"], external_status_recorded: ["ادارے کی حالت درج ہوئی", "ادارے دی حالت درج ہوئی"],
  reference_recorded: ["حوالہ درج ہوا", "حوالہ درج ہویا"], follow_up_scheduled: ["یاد دہانی مقرر ہوئی", "یاد دہانی مقرر ہوئی"],
  report_generated: ["رپورٹ بنی", "رپورٹ بنی"], handoff: ["کارکن کی اطلاع درج ہوئی", "مزدور دی خبر درج ہوئی"],
  "District": ["ضلع", "ضلع"], "Search nearby": ["قریبی مدد تلاش کریں", "نیڑے مدد لبھو"], "All services": ["تمام خدمات", "ساریاں سہولتاں"],
  labour: ["محنت کے دفاتر", "محنت دے دفتر"], legal_aid: ["قانونی امداد", "قانونی مدد"], workers_welfare: ["کارکنوں کی فلاح", "مزدوراں دی بھلائی"],
  mines: ["کان کنی کے کارکن", "کاناں دے مزدور"], pension: ["پنشن", "پنشن"],
  "Use approximate location once": ["ایک بار اندازاً مقام استعمال کریں", "اک واری نیڑے دا ٹکانا ورتو"],
  "If permitted, your rounded location is sent once to Google Maps to estimate driving distance.": ["اجازت پر اندازاً مقام ایک مرتبہ گوگل میپس کو بھیجا جائے گا تاکہ گاڑی کا فاصلہ معلوم ہو۔", "اجازت نال نیڑے دا ٹکانا اک واری گوگل میپس نوں بھیجیا جاوے گا تاں جو گڈی دا فاصلہ لبھے۔"],
  "Location is unavailable. Search by district or try again.": ["مقام دستیاب نہیں۔ ضلع سے تلاش کریں یا دوبارہ کوشش کریں۔", "ٹکانا دستیاب نئیں۔ ضلع نال لبھو یا فیر کوشش کرو۔"],
  "Verified destinations": ["تصدیق شدہ مقامات", "تصدیق شدہ تھاماں"], "Destination details": ["مقام کی تفصیل", "تھاں دی تفصیل"],
  "No verified phone listed.": ["کوئی تصدیق شدہ نمبر دستیاب نہیں۔", "کوئی تصدیق شدہ نمبر دستیاب نئیں۔"],
  "Phone source": ["فون کا ماخذ", "فون دا ذریعہ"], "Phone": ["فون", "فون"], "Directions": ["راستہ", "راہ"],
  "Open in Google Maps": ["گوگل میپس میں کھولیں", "گوگل میپس وچ کھولو"], "Estimated drive (minutes)": ["گاڑی کا اندازاً وقت (منٹ)", "گڈی دا اندازاً ویلا (منٹ)"],
  "Emergency contacts": ["ہنگامی رابطے", "ہنگامی رابطے"],
  "Record with microphone": ["مائیک سے ریکارڈ کریں", "مائیک نال ریکارڈ کرو"], "Stop recording": ["ریکارڈنگ روکیں", "ریکارڈنگ روکو"],
  "With your permission, audio is sent to HaqMera for transcription. Review the text before saving or searching.": ["اجازت ملنے پر آڈیو لکھائی میں بدلنے کے لیے حق میرا کو بھیجی جائے گی۔ استعمال سے پہلے متن دیکھیں۔", "اجازت نال آڈیو لکھت بناؤن لئی حق میرا نوں بھیجی جاوے گی۔ ورتن توں پہلاں لکھت ویکھو۔"],
  "Microphone unavailable. Type instead.": ["مائیک دستیاب نہیں۔ لکھ کر درج کریں۔", "مائیک دستیاب نئیں۔ لکھ کے درج کرو۔"],
  "No speech heard. Try again or type.": ["آواز سنائی نہیں دی۔ دوبارہ کوشش کریں یا لکھیں۔", "آواز سنائی نئیں دتی۔ فیر کوشش کرو یا لکھو۔"],
  "document_type": ["دستاویز کی قسم", "دستاویز دی قسم"], "worker_name": ["کارکن کا نام", "مزدور دا ناں"],
  "employer_name": ["آجر کا نام", "مالک دا ناں"], "payment_amount": ["ادائیگی کی رقم", "ادائیگی دی رقم"],
  "payment_amount_kind": ["ادائیگی کی قسم", "ادائیگی دی قسم"], "payment_date": ["ادائیگی کی تاریخ", "ادائیگی دی تاریخ"],
  "transaction_reference": ["لین دین کا حوالہ", "لین دین دا حوالہ"], "salary_period_from": ["تنخواہ کی مدت کا آغاز", "تنخواہ دی مدت دا شروع"],
  "salary_period_to": ["تنخواہ کی مدت کا اختتام", "تنخواہ دی مدت دا آخر"], "employment_detail": ["ملازمت کی تفصیل", "نوکری دی تفصیل"],
  "statement": ["بیان", "بیان"], "relevant_date": ["متعلقہ تاریخ", "متعلقہ تاریخ"],
  occupation: ["پیشہ", "کم"], employment_type: ["ملازمت کی قسم", "نوکری دی قسم"],
  province: ["صوبہ", "صوبہ"], district: ["ضلع", "ضلع"],
  islamabad_capital_territory: ["اسلام آباد (وفاقی علاقہ)", "اسلام آباد (وفاقی علاقہ)"],
  azad_jammu_kashmir: ["آزاد جموں و کشمیر", "آزاد جموں تے کشمیر"],
  employment_start: ["ملازمت شروع ہونے کی تاریخ", "نوکری شروع ہون دی تاریخ"],
  period_start: ["مدت کا آغاز", "مدت دا شروع"], period_end: ["مدت کا اختتام", "مدت دا آخر"],
  agreed_arrangement: ["اجرت کی طے شدہ بنیاد", "مزدوری دی طے ہوئی بنیاد"],
  agreed_rate_pkr: ["طے شدہ اجرت کی شرح (PKR)", "طے ہوئی مزدوری دی شرح (PKR)"],
  agreed_standard_hours_per_day: ["روزانہ طے شدہ گھنٹے", "روز دے طے ہوئے گھنٹے"],
  agreed_working_days_per_week: ["ہفتہ وار طے شدہ دن", "ہفتے دے طے ہوئے دن"],
  agreed_working_days_per_month: ["ماہانہ طے شدہ دن", "مہینے دے طے ہوئے دن"],
  agreed_overtime_multiplier: ["اوور ٹائم کی طے شدہ شرح کا ضرب", "اوور ٹائم دی طے ہوئی شرح دا گنا"],
  authorized_deductions_applied_pkr: ["حساب میں منظور شدہ کٹوتیاں (PKR)", "حساب وچ منظور ہوئیاں کٹوتیاں (PKR)"],
  advances_applied_pkr: ["حساب میں شامل پیشگی رقم (PKR)", "حساب وچ شامل پیشگی رقم (PKR)"],
  unexplained_deductions_pkr: ["بغیر وضاحت کی کٹوتیاں (PKR)", "وضاحت توں بغیر کٹوتیاں (PKR)"],
  "no_receipts": ["رسیدیں دستیاب نہیں", "رسیداں دستیاب نئیں"], "no_contract": ["معاہدہ دستیاب نہیں", "معاہدہ دستیاب نئیں"],
  "no_attendance": ["حاضری دستیاب نہیں", "حاضری دستیاب نئیں"], "no_employment_terms": ["ملازمت کی شرائط دستیاب نہیں", "نوکری دیاں شرطاں دستیاب نئیں"],
  "expected_pkr": ["متوقع اجرت (PKR)", "متوقع اجرت (PKR)"], "received_pkr": ["موصولہ اجرت (PKR)", "ملی اجرت (PKR)"],
  "outstanding_pkr": ["بقایا رقم (PKR)", "بقایا رقم (PKR)"], "advances_pkr": ["پیشگی ادائیگی (PKR)", "پیشگی ادائیگی (PKR)"],
  "deductions_pkr": ["کٹوتی (PKR)", "کٹوتی (PKR)"], "ledger_incomplete": ["اجرت کا ریکارڈ نامکمل ہے", "اجرت دا ریکارڈ ادھورا اے"],
  "full_period_ledger_required_for_outstanding": ["بقایا رقم کے لیے پوری مدت کا ریکارڈ درکار ہے", "بقایا رقم لئی پوری مدت دا ریکارڈ چاہیدا اے"],
  "document_authenticity_unverified": ["دستاویز کی اصلیت تصدیق شدہ نہیں", "دستاویز دی اصلیت تصدیق شدہ نئیں"],
  "contract_draft_only": ["معاہدہ ابھی مسودہ ہے", "معاہدہ ہلے مسودہ اے"],
  "ledger_window_outside_period": ["اجرت کا ریکارڈ منتخب مدت سے باہر ہے", "اجرت دا ریکارڈ چنی مدت توں باہر اے"],
  "conflicting_ledger_windows": ["اجرت کے ریکارڈ میں تضاد ہے", "اجرت دے ریکارڈ وچ فرق اے"],
  "overlapping_ledger_windows": ["اجرت کے ریکارڈ کی مدتیں آپس میں ملتی ہیں", "اجرت دے ریکارڈ دیاں مدتاں آپس وچ رلدیاں نیں"],
  "conflicting_reviewed_extractions": ["جائزہ شدہ ثبوت میں تضاد ہے", "پڑتال کیتے ثبوت وچ فرق اے"],
  "evidence_date_in_future": ["ثبوت میں مستقبل کی تاریخ ہے", "ثبوت وچ آؤن والے ویلے دی تاریخ اے"],
  "evidence_date_invalid": ["ثبوت کی تاریخ درست نہیں", "ثبوت دی تاریخ ٹھیک نئیں"],
  "evidence_date_outside_period": ["ثبوت کی تاریخ منتخب مدت سے باہر ہے", "ثبوت دی تاریخ چنی مدت توں باہر اے"],
  "evidence_salary_period_reversed": ["ثبوت میں تنخواہ کی تاریخیں الٹی ہیں", "ثبوت وچ تنخواہ دیاں تاریخاں الٹ نیں"],
  "evidence_payment_amount_invalid": ["ثبوت میں ادائیگی کی رقم درست نہیں", "ثبوت وچ ادائیگی دی رقم ٹھیک نئیں"],
  "receipt_amount_type_unknown": ["رسید کی رقم کی قسم معلوم نہیں", "رسید دی رقم دی قسم پتا نئیں"],
  "receipt_amount_component_unavailable": ["رسید کی مطلوبہ رقم دستیاب نہیں", "رسید دی لوڑ والی رقم دستیاب نئیں"],
  "receipt_amount_differs_from_recorded_payment": ["رسید کی رقم درج ادائیگی سے مختلف ہے", "رسید دی رقم درج ادائیگی توں وکھ اے"],
  "receipt_date_differs_from_recorded_payment": ["رسید کی تاریخ درج ادائیگی سے مختلف ہے", "رسید دی تاریخ درج ادائیگی توں وکھ اے"],
  "review_missing_info": ["گم شدہ معلومات کا جائزہ لیں", "لوڑ والی معلومات ویکھو"],
  "review_diary_records": ["ڈائری کے اندراجات دیکھیں", "ڈائری دے اندراج ویکھو"],
  "review_cited_provisions": ["درج قانونی دفعات دیکھیں", "دسیاں قانونی دفعات ویکھو"],
  "received_on": ["موصولہ اجرت (PKR)", "ملی اجرت (PKR)"],
  "expected_on": ["متوقع اجرت (PKR)", "متوقع اجرت (PKR)"], "regular_on": ["معمول کی اجرت (PKR)", "عام اجرت (PKR)"],
  "overtime_on": ["اوور ٹائم (PKR)", "اوور ٹائم (PKR)"], "gross": ["کل رقم", "کل رقم"], "cash": ["نقد رقم", "نقد رقم"],
  "worker_account": ["کارکن کا بیان", "مزدور دا بیان"], "submission_confirmed_by_user": ["کارکن نے جمع کرانے کی تصدیق کی", "مزدور نے جمع کراؤن دی تصدیق کیتی"],
  "ledger_unavailable": ["اجرت کا ریکارڈ دستیاب نہیں", "اجرت دا ریکارڈ دستیاب نئیں"], "review_findings": ["نتائج کا جائزہ لیں", "نتیجے ویکھو"],
  "add_missing_evidence": ["درکار ثبوت شامل کریں", "لوڑ والے ثبوت پاؤ"], "resolve_uncertainties": ["غیر یقینی معلومات واضح کریں", "غیر یقینی معلومات واضح کرو"],
  "prepare_complaint_draft": ["شکایت کا مسودہ تیار کریں", "شکایت دا مسودہ تیار کرو"],
  "document_extracted": ["دستاویز سے اخذ", "دستاویز توں کڈھیا"], "legally_sourced": ["قانونی ماخذ سے", "قانونی ذریعے توں"],
  "system_calculated": ["نظام کا حساب", "نظام دا حساب"], "user_reported": ["کارکن کا بیان", "مزدور دا بیان"],
  "verified_legal_source": ["تصدیق شدہ قانونی ماخذ", "تصدیق شدہ قانونی ذریعہ"], "evidence_extracted": ["ثبوت سے اخذ", "ثبوت توں کڈھیا"],
  "verified": ["تصدیق شدہ", "تصدیق شدہ"], "unverified": ["غیر تصدیق شدہ", "غیر تصدیق شدہ"],
};
export const casesText = (language: data.Language, key: string) =>
  (language !== "en" ? copy[key]?.[language === "ur" ? 0 : 1] : undefined) ??
  (copy[key] && /^[a-z_]+$/.test(key) ? key.replaceAll("_", " ").replace(/^./, c => c.toUpperCase()) : translate(key, language));
// Design labels fall back to the shared shell dictionary when the cases copy has no entry.
/** Worker or backend data keeps its own direction inside right-to-left screens. */
export const dataDirection = (value?: string | null) =>
  ({ writingDirection: value && /[\u0600-\u06ff]/.test(value) ? "rtl" : "ltr" }) as const;
export function designText(language: data.Language, key: string) {
  if (language === "en") return casesText(language, key);
  // Urdu keeps the approved shell wording; Shahmukhi prefers the reviewed cases copy.
  const shell = language === "ur" ? extraUr[key] ?? translate(key, language) : translate(key, language);
  const cases = casesText(language, key);
  return language === "ur" ? (shell !== key ? shell : cases) : (cases !== key ? cases : shell);
}
export function useCaseLocale() {
  const { locale: language } = useLocale();
  return { language, text: (key: string) => casesText(language, key), design: (key: string) => designText(language, key) };
}

export const caseStyles = StyleSheet.create({
  scroll: { position: "absolute", start: 12, end: 12, bottom: 30 },
  body: { gap: 10, paddingTop: 2, paddingBottom: 10, paddingHorizontal: 1 },
  card: { borderRadius: 17, borderWidth: 0.9, borderColor: "white", backgroundColor: "#fffffbd6", padding: 12, gap: 8,
    boxShadow: "0px 3px 5px #65482d20" },
  row: { flexDirection: "row", flexWrap: "wrap", gap: 7, alignItems: "center" },
  text: { fontSize: 12, lineHeight: 17 },
  heading: { fontFamily: "Inter_700Bold", fontSize: 13.5, lineHeight: 19, letterSpacing: -0.4 },
  input: { minHeight: 44, borderWidth: 1, borderColor: "#d6e2c9", backgroundColor: "#fffefb", borderRadius: 12, padding: 9,
    color: "#06351d", fontSize: 13 },
  button: { minWidth: 48, minHeight: 48, justifyContent: "center", paddingHorizontal: 12, paddingVertical: 6, borderRadius: 15,
    backgroundColor: "#f1f7e8", borderWidth: 0.9, borderColor: "white", boxShadow: "0px 2px 4px #65482d18" },
  buttonText: { fontFamily: "Inter_700Bold", fontSize: 11.5 },
  selected: { backgroundColor: "#dbefc4", borderColor: "#9fd07c" },
  line: { borderBottomWidth: 0.7, borderBottomColor: "#e5ded8", paddingBottom: 7, gap: 3 },
});
export function CaseText({ children, heading, raw = false, ltr = false, style }: {
  children: string; heading?: boolean; raw?: boolean; ltr?: boolean; style?: object;
}) {
  const { language, text } = useCaseLocale();
  return <Label translateContent={false} accessibilityRole={heading ? "header" : undefined}
    style={[caseStyles.text, heading && caseStyles.heading, { textAlign: language === "en" ? "left" : "right" },
      ltr && { writingDirection: "ltr" }, style]}>
    {raw ? children : text(children)}
  </Label>;
}
export function CaseButton({ label, onPress, disabled, selected, raw, icon }: {
  label: string; onPress: () => void; disabled?: boolean; selected?: boolean; raw?: boolean; icon?: IconName;
}) {
  const { text } = useCaseLocale();
  return <Pressable accessibilityRole="button" accessibilityLabel={raw ? label : text(label)} disabled={disabled}
    accessibilityState={{ selected, disabled }} aria-pressed={selected} onPress={onPress}
    style={({ pressed }) => [caseStyles.button, selected && caseStyles.selected, disabled && { opacity: .48 }, pressed && { opacity: .75 }]}>
    <View style={caseStyles.row}>
      {icon && <Icon name={icon} size={18} color="#078122" />}
      <CaseText raw={raw} style={caseStyles.buttonText}>{label}</CaseText>
    </View>
  </Pressable>;
}
export function CaseInput({ label, value, onChange, maxLength, multi, ltr }: {
  label: string; value: string; onChange: (value: string) => void; maxLength?: number; multi?: boolean; ltr?: boolean;
}) {
  const { language, text } = useCaseLocale();
  return <View style={{ gap: 4 }}>
    <CaseText style={caseStyles.buttonText}>{label}</CaseText>
    <TextInput accessibilityLabel={text(label)} value={value} onChangeText={onChange} maxLength={maxLength}
      multiline={multi} autoCorrect={false}
      style={[caseStyles.input, multi && { minHeight: 80, textAlignVertical: "top" },
        { textAlign: language === "en" ? "left" : "right", writingDirection: ltr || language === "en" ? "ltr" : "rtl",
          fontFamily: ltr || language === "en" ? "Inter_400Regular" : arabicFont() }]} />
  </View>;
}

const heroArt = { cases: require("./assets/cases-hero.png"), worker: require("./assets/worker-hero.png") };
/** The approved page header: brand, back and notification buttons, hero portrait, title and the green-orange wave. */
export function CaseFrame({ height, title, subtitle, icon, art, titleSize = 23, onBack, onNotifications, dialog, children }: {
  height: number; title: string; subtitle: string; icon: IconName; art: keyof typeof heroArt; titleSize?: number;
  onBack: () => void; onNotifications?: () => void; dialog?: React.ReactNode; children: React.ReactNode;
}) {
  const { language, design } = useCaseLocale();
  const h = height / 600;
  return <>
    <View style={StyleSheet.absoluteFill} accessibilityElementsHidden={!!dialog}
      importantForAccessibility={dialog ? "no-hide-descendants" : "auto"}
      {...(Platform.OS === "web" ? { inert: !!dialog, "aria-hidden": !!dialog } : {})}>
      <LinearGradient colors={["#fff4ef", "#fdf8f4", "#fff6f0"]} style={StyleSheet.absoluteFill} />
      <View style={{ position: "absolute", top: 10 * h, left: 0, right: 0, alignItems: "center" }}><Brand /></View>
      <Pressable accessibilityRole="button" accessibilityLabel={design("Go back")} onPress={onBack} hitSlop={9}
        style={({ pressed }) => [frame.round, { left: 17, top: 26 * h }, pressed && { opacity: .75 }]}>
        <Icon name={language === "en" ? "arrow-left" : "arrow-right"} size={23} />
      </Pressable>
      {onNotifications && <Pressable accessibilityRole="button" accessibilityLabel={design("Notifications")} onPress={onNotifications}
        hitSlop={9} style={({ pressed }) => [frame.round, { right: 16, top: 26 * h }, pressed && { opacity: .75 }]}>
        <Icon name="bell-outline" size={20} />
        <View style={{ position: "absolute", top: 0, right: 1, width: 6, height: 6, borderRadius: 4, backgroundColor: "#ff931d" }} />
      </Pressable>}
      <View pointerEvents="none" style={{ position: "absolute", left: -10, top: 28 * h, width: 179, height: 126 * h, overflow: "hidden" }}>
        <Image source={heroArt[art]} resizeMode="contain" accessible={false}
          style={{ width: 190, height: 195 * h, position: "absolute", top: 0, left: -4 }} />
      </View>
      <View style={{ position: "absolute", left: 164, right: 14, top: 65 * h }}>
        <View style={{ flexDirection: language === "en" ? "row" : "row-reverse", alignItems: "center", gap: 6 }}>
          <Icon name={icon} size={32} />
          <Label translateContent={false} accessibilityRole="header"
            style={{ fontFamily: "Inter_700Bold", letterSpacing: -0.8, flex: 1, fontSize: language === "en" ? titleSize : Math.min(titleSize, 21) }}>
            {design(title)}
          </Label>
        </View>
        <Label translateContent={false} style={{ fontSize: 10.1, lineHeight: 13, color: "#343b37", marginTop: 5 }}>{design(subtitle)}</Label>
      </View>
      <Svg pointerEvents="none" width={390} height={31 * h} viewBox="0 0 390 50" preserveAspectRatio="none"
        style={{ position: "absolute", top: 128 * h }}>
        <Path d="M0 4 Q97 67 221 25 Q324 -8 390 19 V50 H0Z" fill="#dcebc7" />
        <Path d="M25 24 Q106 64 229 22 Q326 -5 390 18" fill="none" stroke="#02853e" strokeWidth="5" />
        <Path d="M178 50 Q298 13 390 29 V50Z" fill="#ffb152" />
      </Svg>
      <Svg pointerEvents="none" width={390} height={31 * h} viewBox="0 0 390 50" preserveAspectRatio="none"
        style={{ position: "absolute", bottom: 0 }}>
        <Path d="M0 2 C90 18 139 70 246 36 C320 10 360 10 390 22 V50 H0Z" fill="#ffd7a8" />
        <Path d="M0 12 C100 26 128 76 247 45 L247 50 H0Z" fill="#ff982e" />
        <Path d="M168 50 C267 50 291 0 390 16 V50Z" fill="#39aa58" />
        <Path d="M230 50 C309 23 350 22 390 25 V50Z" fill="#008c42" />
      </Svg>
      {children}
    </View>
    {dialog}
  </>;
}
/** The rounded gradient tile used for every tool row in the approved design. */
export function CaseTile({ label, icon, onPress, primary, selected, disabled, tint = "#eff6e6", raw }: {
  label: string; icon: IconName; onPress: () => void; primary?: boolean; selected?: boolean; disabled?: boolean; tint?: string; raw?: boolean;
}) {
  const { design } = useCaseLocale();
  const name = raw ? label : design(label);
  const fill = selected ? "#e2f2d2" : tint;
  return <Pressable accessibilityRole="button" accessibilityLabel={name} accessibilityState={{ selected, disabled }}
    aria-pressed={selected} disabled={disabled} onPress={onPress}
    style={({ pressed }) => [frame.tile, { backgroundColor: primary ? "#05832f" : fill },
      selected && { borderColor: "#9fd07c" }, disabled && { opacity: .5 }, pressed && { opacity: .75 }]}>
    <LinearGradient colors={primary ? ["#087b31", "#005c2a"] : ["#fffdfa", fill]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }}
      style={[StyleSheet.absoluteFill, { borderRadius: 15 }]} />
    <Icon name={icon} size={25} color={primary ? "white" : "#078122"} />
    <Label translateContent={false} style={[frame.tileLabel, { color: primary ? "white" : "#06351d" }]}>{name}</Label>
  </Pressable>;
}
export const frame = StyleSheet.create({
  round: { position: "absolute", zIndex: 1, width: 48, height: 48, borderRadius: 24, backgroundColor: "#fffdfb", alignItems: "center",
    justifyContent: "center", boxShadow: "0px 2px 4px #68533822" },
  row: { position: "absolute", left: 13, right: 13, flexDirection: "row", gap: 6 },
  tile: { flex: 1, minWidth: 0, borderWidth: 0.9, borderColor: "white", borderRadius: 16, alignItems: "center", justifyContent: "center",
    gap: 4, paddingHorizontal: 4, boxShadow: "0px 3px 5px #65482d18" },
  tileLabel: { width: "100%", fontFamily: "Inter_700Bold", fontSize: 9.7, textAlign: "center", letterSpacing: -0.3 },
  card: { position: "absolute", left: 12, right: 12, borderRadius: 17, borderWidth: 0.9, borderColor: "white",
    backgroundColor: "#ffffffb5", boxShadow: "0px 3px 5px #65482d20" },
});
export function CaseRow({ children }: { children: React.ReactNode }) {
  return <View style={caseStyles.row}>{children}</View>;
}
export function CaseCard({ children }: { children: React.ReactNode }) {
  return <View style={caseStyles.card}>{children}</View>;
}
export function CaseBody({ top, children }: { top: number; children: React.ReactNode }) {
  const { language } = useCaseLocale();
  return <ScrollView testID="cases-module-content" style={[caseStyles.scroll, { top }]} keyboardShouldPersistTaps="handled"
    contentContainerStyle={[caseStyles.body, { direction: language === "en" ? "ltr" : "rtl" }]}>{children}</ScrollView>;
}
export function CaseValue({ title, value, ltr, date }: {
  title: string; value?: string | number | null; ltr?: boolean; date?: boolean;
}) {
  const { language } = useCaseLocale();
  return value === undefined || value === null || value === "" ? null :
    <View style={caseStyles.line}><CaseText style={{ fontSize: 11, color: "#56645a" }}>{title}</CaseText>
      <CaseText raw ltr={ltr} style={caseStyles.buttonText}>{date ? shortDate(String(value), language) : String(value)}</CaseText></View>;
}
export function Choices<T extends string>({ options, value, onChange, disabled }: {
  options: readonly T[]; value: T; onChange: (value: T) => void; disabled?: boolean;
}) {
  return <CaseRow>{options.map(option => <CaseButton key={option} label={option} selected={option === value}
    onPress={() => onChange(option)} disabled={disabled} />)}</CaseRow>;
}
function errorLabel(error: unknown) {
  if (!(error instanceof ApiError)) return "Service unavailable. Try again.";
  if (error.status === 401) return "Sign in again to continue.";
  if (error.status === 404) return "This item is unavailable.";
  if (error.status === 409) return "This has changed. Reload and review the latest details.";
  if (error.status === 429) return "Too many requests. Wait before trying again.";
  if (error.status === 413 || error.status === 415) return "This file type or size is unsupported.";
  if (error.status === 422) return "Check the details and try again.";
  if (error.code === "NETWORK") return "Connection interrupted. Check the current state before trying again.";
  if (error.code === "CONSENT_REQUIRED") return "Allow evidence and wage records to be saved for your investigations and cases.";
  if (error.status === 403) return "This action is unavailable for your account.";
  return "Service unavailable. Try again.";
}
export function RequestState({ busy, error, retry }: { busy?: boolean; error?: unknown; retry?: () => void }) {
  const { text } = useCaseLocale();
  const delay = error instanceof ApiError && error.status === 429 ? (error.retryAfterSeconds ?? 5) * 1000 : 0;
  const [wait, setWait] = useState(false);
  useEffect(() => {
    setWait(Boolean(delay));
    if (!delay) return;
    const timer = setTimeout(() => setWait(false), delay);
    return () => clearTimeout(timer);
  }, [error, delay]);
  return <>
    {busy && <CaseRow><ActivityIndicator accessibilityLabel={text("Loading…")} /><CaseText>Loading…</CaseText></CaseRow>}
    {error != null && <View accessibilityRole="alert" style={{ gap: 6 }}>
      <CaseText>{typeof error === "string" ? error : errorLabel(error)}</CaseText>
      {retry && <CaseButton label="Retry" disabled={wait || busy} onPress={retry} />}
    </View>}
  </>;
}
export function useResource<T>(key: string | undefined, read: (signal: AbortSignal) => Promise<T>, keepOnRefresh = false) {
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision(v => v + 1), []);
  const [state, setState] = useState<{ key: string; value?: T; error?: unknown; busy?: boolean }>();
  const reader = useRef(read);
  reader.current = read;
  useEffect(() => {
    if (key === undefined) return;
    const controller = new AbortController();
    setState(previous => ({ key, value: keepOnRefresh && previous?.key === key ? previous.value : undefined, busy: true }));
    void reader.current(controller.signal).then(value => {
      if (!controller.signal.aborted) setState({ key, value });
    }, error => {
      if (!controller.signal.aborted) setState(previous => ({ key, value: previous?.value, error }));
    });
    return () => controller.abort();
  }, [key, revision, keepOnRefresh]);
  const active = state?.key === key ? state : undefined;
  return { value: active?.value, error: active?.error, busy: key !== undefined && (!active || Boolean(active.busy)),
    refresh };
}
export function useCaseAction() {
  const current = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const [retry, setRetry] = useState<() => void>();
  useEffect(() => () => current.current?.abort(), []);
  const clear = useCallback(() => { setError(undefined); setRetry(undefined); }, []);
  const cancel = useCallback(() => { current.current?.abort(); current.current = null; setBusy(false); }, []);
  async function run<T>(work: (signal: AbortSignal) => Promise<T>, apply: (value: T) => void,
    { retryable = false, conflict }: { retryable?: boolean; conflict?: () => void } = {}) {
    if (current.current) return;
    const controller = new AbortController();
    current.current = controller;
    clear();
    setBusy(true);
    try {
      const value = await work(controller.signal);
      if (!controller.signal.aborted) apply(value);
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(failure);
        if (failure instanceof ApiError && failure.status === 409 && failure.code !== "IDEMPOTENCY_CONFLICT" && conflict) conflict();
        else if (retryable) setRetry(() => () => void run(work, apply, { retryable, conflict }));
      }
    } finally {
      if (current.current === controller) { current.current = null; setBusy(false); }
    }
  }
  return { run, busy, error, retry, clear, cancel, setError };
}
type Action = ReturnType<typeof useCaseAction>;
export function ActionState({ action, consent }: { action: Action; consent?: boolean }) {
  const consentAction = useCaseAction();
  const needsConsent = consent && action.error instanceof ApiError && action.error.code === "CONSENT_REQUIRED";
  return <>
    <RequestState busy={action.busy} error={action.error} retry={needsConsent ? undefined : action.retry} />
    {needsConsent && <CaseButton label="Allow wage and evidence storage" disabled={consentAction.busy}
      onPress={() => void consentAction.run(data.grantWageConsent, () => {
        if (action.retry) action.retry();
        else action.clear();
      }, { retryable: true })} />}
    <RequestState busy={consentAction.busy} error={consentAction.error} retry={consentAction.retry} />
  </>;
}
export function safeHttps(url?: string | null): string | undefined {
  if (!url) return;
  try {
    const target = new URL(url);
    if (target.protocol === "https:" && !target.username && !target.password) return target.href;
  } catch { /* invalid URI */ }
}
function safePortal(url?: string | null) {
  const target = safeHttps(url);
  return target && new URL(target).hostname.endsWith(".gov.pk") ? target : undefined;
}
export function CaseLink({ label, url, raw }: { label: string; url?: string; raw?: boolean }) {
  const action = useCaseAction();
  const { text } = useCaseLocale();
  if (!url) return null;
  return <>
    <Pressable accessibilityRole="link" accessibilityLabel={raw ? label : text(label)} style={caseStyles.button}
      onPress={() => void action.run(() => Linking.openURL(url), () => {}, { retryable: true })}>
      <CaseText raw={raw}>{label}</CaseText>
    </Pressable>
    <RequestState error={action.error} retry={action.retry} />
  </>;
}
export function phoneUrl(phone?: string | null) {
  if (phone && /^\+?[\d\s()-]+$/.test(phone)) return "tel:" + phone.replace(/[^\d+]/g, "");
}
export async function saveDownload(response: Response, filename: string, signal: AbortSignal) {
  if (filename.endsWith(".pdf") && response.headers.get("Content-Type")?.split(";")[0] !== "application/pdf") {
    throw new Error("Invalid PDF response");
  }
  if (Platform.OS === "web") {
    const bytes = await response.blob();
    if (signal.aborted) return;
    const url = URL.createObjectURL(bytes);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    const release = () => URL.revokeObjectURL(url);
    signal.addEventListener("abort", release, { once: true });
    setTimeout(() => { signal.removeEventListener("abort", release); release(); }, 1000);
    return;
  }
  const bytes = new Uint8Array(await response.arrayBuffer());
  if (signal.aborted || !await Sharing.isAvailableAsync()) throw new Error("Sharing unavailable");
  if (signal.aborted) return;
  const folder = Paths.cache;
  const file = new CacheFile(folder, newIdempotencyKey() + "-" + filename);
  try {
    file.write(bytes);
    await Sharing.shareAsync(file.uri, { mimeType: response.headers.get("Content-Type") ?? undefined });
  } finally {
    if (file.exists) file.delete();
  }
}
export function validCaseDate(value: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(Date.parse(value)) &&
    new Date(value).toISOString().slice(0, 10) === value;
}
export const shortDate = (value: string, language: data.Language) =>
  formatDate(value, language, validCaseDate(value) ? { dateStyle: "medium" } :
    { dateStyle: "medium", timeStyle: "short", ...(language !== "en" && { hourCycle: "h23" }) });
export function EvidenceChoices({ items, selected, onChange }: {
  items: data.Evidence[]; selected: string[]; onChange: (selected: string[]) => void;
}) {
  const { text } = useCaseLocale();
  return <CaseRow>{items.map(item => {
    const id = item.evidence_id;
    return <CaseButton key={id} label={item.title ?? text(item.category) + " " + id} raw selected={selected.includes(id)}
      onPress={() => onChange(selected.includes(id) ? selected.filter(value => value !== id) : [...selected, id])} />;
  })}</CaseRow>;
}

export function VoiceInput({ onText }: { onText: (value: string) => void }) {
  const { language } = useCaseLocale();
  const action = useCaseAction();
  const capture = useRef<{ media?: MediaRecorder; stream?: MediaStream; timer?: ReturnType<typeof setTimeout> }>({});
  const alive = useRef(false);
  const [recording, setRecording] = useState(false);
  const [opening, setOpening] = useState(false);
  useEffect(() => {
    alive.current = true;
    const active = capture.current;
    return () => {
      alive.current = false;
      clearTimeout(active.timer);
      if (active.media) {
        active.media.onstop = null;
        active.media.ondataavailable = null;
        active.media.onerror = null;
        if (active.media.state !== "inactive") active.media.stop();
      }
      active.stream?.getTracks().forEach(track => track.stop());
    };
  }, []);
  if (language === "pa") return null; // Phase 8 launches experimental Punjabi speech as text-first.
  const mime = Platform.OS === "web" && typeof MediaRecorder !== "undefined" &&
    ["audio/webm;codecs=opus", "audio/ogg;codecs=opus"].find(type => MediaRecorder.isTypeSupported(type));
  async function start() {
    if (!mime || !navigator.mediaDevices?.getUserMedia || opening || recording || action.busy) return;
    action.clear();
    setOpening(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!alive.current) { stream.getTracks().forEach(track => track.stop()); return; }
      capture.current.stream = stream;
      const media = new MediaRecorder(stream, { mimeType: mime });
      capture.current.media = media;
      const chunks: Blob[] = [];
      const finish = () => {
        clearTimeout(capture.current.timer);
        stream.getTracks().forEach(track => track.stop());
        capture.current.media = undefined;
        capture.current.stream = undefined;
        setRecording(false);
      };
      media.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      media.onerror = () => { media.onstop = null; finish(); action.setError("Microphone unavailable. Type instead."); };
      media.onstop = () => {
        finish();
        if (!chunks.length) { action.setError("No speech heard. Try again or type."); return; }
        const type = String(mime).split(";")[0]!;
        const audio = new File(chunks, type === "audio/webm" ? "recording.webm" : "recording.ogg", { type });
        const key = newIdempotencyKey();
        const utterance = newIdempotencyKey();
        let session: string | undefined;
        void action.run(async signal => {
          session ??= (await data.createSpeechSession(language, key, signal)).session_id;
          return data.transcribeSpeech(session, audio, language, utterance, signal);
        }, result => {
          if (result.status === "ok" && result.text.trim()) onText(result.text);
          else action.setError(result.status === "no_speech" ? "No speech heard. Try again or type." : "Service unavailable. Try again.");
        }, { retryable: true });
      };
      media.start();
      setRecording(true);
      capture.current.timer = setTimeout(() => { if (media.state === "recording") media.stop(); }, 25000);
    } catch {
      capture.current.stream?.getTracks().forEach(track => track.stop());
      capture.current.stream = undefined;
      action.setError("Microphone unavailable. Type instead.");
    } finally {
      if (alive.current) setOpening(false);
    }
  }
  if (!mime) return <CaseText>Microphone unavailable. Type instead.</CaseText>;
  return <>
    <CaseText>With your permission, audio is sent to HaqMera for transcription. Review the text before saving or searching.</CaseText>
    <CaseButton label={recording ? "Stop recording" : "Record with microphone"} icon="microphone"
      disabled={opening || action.busy} onPress={() => {
        if (recording) capture.current.media?.stop();
        else void start();
      }} />
    <RequestState busy={opening} />
    <ActionState action={action} />
  </>;
}

const mimeByExtension: Record<string, string> = {
  jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", webp: "image/webp", pdf: "application/pdf",
  txt: "text/plain", mp3: "audio/mpeg", m4a: "audio/mp4", ogg: "audio/ogg", wav: "audio/wav",
};
const mimeAliases: Record<string, string> = { "audio/x-m4a": "audio/mp4", "audio/x-wav": "audio/wav" };
async function chooseFile(): Promise<data.UploadAsset | null> {
  const result = await DocumentPicker.getDocumentAsync({
    type: [...data.evidenceTypes], copyToCacheDirectory: false, multiple: false, base64: false,
  });
  const asset = result.assets?.[0];
  if (!asset) return null;
  const declared = asset.mimeType || asset.file?.type || "";
  const mime = mimeAliases[declared] ?? (declared && declared !== "application/octet-stream" ? declared :
    mimeByExtension[asset.name.split(".").pop()?.toLowerCase() ?? ""] || "");
  const size = asset.size ?? asset.file?.size;
  if (!(data.evidenceTypes as readonly string[]).includes(mime) || size === 0 || (size ?? 0) > data.evidenceMaxBytes) {
    throw new ApiError(415, "VALIDATION_ERROR", "");
  }
  const file = asset.file;
  if (Platform.OS === "web" && !file) throw new Error("Missing file bytes");
  return {
    name: asset.name, mime, size,
    value: file ? (file.type === mime ? file : new File([file], asset.name, { type: mime })) :
      { uri: asset.uri, type: mime, name: asset.name },
  };
}

export function useEvidencePages() {
  const list = useResource("evidence", signal => data.listEvidence(signal));
  const more = useCaseAction();
  const [pages, setPages] = useState<{ items: data.Evidence[]; next_cursor: string | null }>();
  const { refresh: refreshList } = list;
  const { cancel, clear } = more;
  const refresh = useCallback(() => {
    cancel();
    clear();
    setPages(undefined);
    refreshList();
  }, [cancel, clear, refreshList]);
  useEffect(() => {
    if (Platform.OS !== "web") return;
    window.addEventListener("haqmera:workflow-updated", refresh);
    return () => window.removeEventListener("haqmera:workflow-updated", refresh);
  }, [refresh]);
  const items = [...new Map([...(list.value?.items ?? []), ...(pages?.items ?? [])].map(item => [item.evidence_id, item])).values()];
  const cursor = pages ? pages.next_cursor : list.value?.next_cursor;
  return { items, cursor, list, more,
    refresh,
    load: () => {
      if (cursor) void more.run(signal => data.listEvidence(signal, cursor), page => setPages(previous => ({
        ...page, items: [...(previous?.items ?? []), ...page.items],
      })), { retryable: true });
    },
  };
}
export function EvidencePager({ vault }: { vault: ReturnType<typeof useEvidencePages> }) {
  return <>
    <RequestState busy={vault.list.busy} error={vault.list.error} retry={vault.refresh} />
    {vault.list.value && !vault.items.length && <CaseText>No evidence yet.</CaseText>}
    {vault.cursor && <CaseButton label="Load more evidence" disabled={vault.more.busy} onPress={vault.load} />}
    <ActionState action={vault.more} />
  </>;
}
function EvidenceVault() {
  const { text } = useCaseLocale();
  const vault = useEvidencePages();
  const [selected, setSelected] = useState<string>();
  const [asset, setAsset] = useState<data.UploadAsset | null>(null);
  const [category, setCategory] = useState<data.EvidenceCategory>("document");
  const [title, setTitle] = useState("");
  const [percent, setPercent] = useState<number>();
  const [cancelled, setCancelled] = useState(false);
  const key = useRef<string | undefined>(undefined);
  const action = useCaseAction();
  const picker = useCaseAction();
  const reset = () => { key.current = undefined; action.clear(); setCancelled(false); };
  function upload() {
    if (!asset || action.busy) return;
    setCancelled(false);
    setPercent(undefined);
    const idempotencyKey = key.current ??= newIdempotencyKey();
    void action.run(signal => data.uploadEvidence(asset, category, title.trim(), idempotencyKey, signal,
      (loaded, total) => { if (!signal.aborted && total > 0) setPercent(Math.min(100, Math.max(0, Math.floor(loaded * 100 / total)))); }), item => {
      setAsset(null);
      setTitle("");
      setSelected(item.evidence_id);
      vault.refresh();
      reset();
    }, { retryable: true });
  }
  return <>
    <CaseCard>
      <CaseText heading>Upload evidence</CaseText>
      <CaseText>JPEG, PNG, WebP, PDF, text, MP3, M4A, Ogg or WAV. Maximum 20 MiB.</CaseText>
      <CaseButton label="Choose evidence file" disabled={action.busy || picker.busy}
        onPress={() => void picker.run(chooseFile, value => { if (value) { setAsset(value); reset(); } })} />
      <ActionState action={picker} />
      {asset && <CaseValue title="Selected file" value={asset.name} />}
      <CaseText>Category</CaseText>
      <Choices options={data.evidenceCategories} value={category} onChange={value => { setCategory(value); reset(); }} disabled={action.busy} />
      {!action.busy && <CaseInput label="File title (optional)" value={title} onChange={value => { setTitle(value); reset(); }} maxLength={160} />}
      <CaseRow>
        <CaseButton label="Upload evidence" icon="image-plus" disabled={!asset || action.busy || picker.busy} onPress={upload} />
        {action.busy && <CaseButton label="Cancel" onPress={() => { action.cancel(); setCancelled(true); }} />}
      </CaseRow>
      {action.busy && <View accessibilityRole="progressbar" accessibilityLabel={text("Uploading…")}
        accessibilityValue={percent === undefined ? undefined : { min: 0, max: 100, now: percent }}
        aria-valuemin={percent === undefined ? undefined : 0} aria-valuemax={percent === undefined ? undefined : 100}
        aria-valuenow={percent}>
        <CaseText>Uploading…</CaseText>
        {percent !== undefined && <CaseText raw ltr>{percent + "%"}</CaseText>}
      </View>}
      {cancelled && <RequestState error="Upload cancelled. Retry to check whether the server received the file." retry={upload} />}
      <ActionState action={action} consent />
    </CaseCard>
    <CaseCard>
      <CaseText heading>Evidence vault</CaseText>
      <CaseButton label="Refresh" onPress={vault.refresh} disabled={vault.list.busy} />
      <EvidenceChoices items={vault.items} selected={selected ? [selected] : []} onChange={ids => setSelected(ids.at(-1))} />
      <EvidencePager vault={vault} />
    </CaseCard>
    {selected && <EvidenceView key={selected} id={selected} />}
  </>;
}
export function EvidenceView({ id }: { id: string }) {
  const { text } = useCaseLocale();
  const item = useResource(id, signal => data.getEvidence(id, signal), true);
  const action = useCaseAction();
  const [extraction, setExtraction] = useState<string>();
  const [signedUrl, setSignedUrl] = useState<{ url: string; expiresAt: number }>();
  const filename = "haqmera-evidence." + (Object.entries(mimeByExtension).find(
    ([, mime]) => mime === item.value?.content_type)?.[0] ?? "bin");
  return <CaseCard>
    <CaseText heading>Evidence details</CaseText>
    <RequestState busy={item.busy} error={item.error} retry={item.refresh} />
    {item.value && <>
      <CaseText raw>{item.value.title ?? text(item.value.category)}</CaseText>
      <CaseValue title="Category" value={text(item.value.category)} />
      <CaseValue title="Media type" value={item.value.content_type} ltr />
      <CaseValue title="Size in bytes" value={item.value.size_bytes} ltr />
      <CaseValue title="Scan status" value={text(item.value.scan_status)} />
      <CaseValue title="Retention date" value={item.value.retention_until ?? text("No date recorded")} ltr={Boolean(item.value.retention_until)} />
      <CaseRow>
        <CaseButton label="Download evidence" disabled={action.busy} icon="download" onPress={() =>
          void action.run(async signal => {
            const result = await data.downloadEvidence(id, signal);
            if (!(result instanceof Response)) return result;
            await saveDownload(result, filename, signal);
          }, setSignedUrl, { retryable: true })} />
        <CaseButton label="Analyse evidence" disabled={action.busy} onPress={() => {
          const key = newIdempotencyKey();
          void action.run(signal => data.analyseEvidence(id, key, signal), result => {
            setExtraction(result.extraction_id);
            item.refresh();
          }, { retryable: true });
        }} />
      </CaseRow>
      {signedUrl && <SignedEvidenceLink {...signedUrl} clear={() => setSignedUrl(undefined)} />}
      {item.value.extraction_ids.map(extractionId => <CaseButton key={extractionId} raw
        label={text("Open extraction") + " " + extractionId} selected={extractionId === extraction}
        onPress={() => setExtraction(extractionId)} />)}
    </>}
    <ActionState action={action} consent />
    {extraction && <ExtractionReview key={extraction} id={extraction} />}
  </CaseCard>;
}
function SignedEvidenceLink({ url, expiresAt, clear }: { url: string; expiresAt: number; clear: () => void }) {
  const action = useCaseAction();
  const clearRef = useRef(clear);
  clearRef.current = clear;
  useEffect(() => {
    const timer = setTimeout(() => clearRef.current(), Math.max(0, expiresAt - Date.now()));
    return () => clearTimeout(timer);
  }, [url, expiresAt]);
  return <>
    <CaseButton label="Open temporary download" icon="download" disabled={action.busy}
      onPress={() => {
        if (Date.now() >= expiresAt) clear();
        else void action.run(() => Linking.openURL(url), clear);
      }} />
    <ActionState action={action} />
  </>;
}
function ExtractionReview({ id }: { id: string }) {
  const saved = useResource(id, signal => data.getExtraction(id, signal));
  const [updated, setUpdated] = useState<data.Extraction>();
  const [fields, setFields] = useState<Record<number, data.FieldReview>>({});
  const action = useCaseAction();
  const { text } = useCaseLocale();
  const extraction = updated ?? saved.value;
  function decide(index: number, decision: data.ReviewDecision, corrected_value?: string) {
    action.clear();
    setFields(previous => ({ ...previous, [index]: {
      field_index: index, decision, ...(decision === "corrected" ? { corrected_value: corrected_value ?? "" } : {}),
    } }));
  }
  const changes = Object.values(fields);
  return <View style={caseStyles.card}>
    <CaseText heading>Extraction review</CaseText>
    <RequestState busy={saved.busy} error={saved.error} retry={saved.refresh} />
    {extraction && <>
      <CaseValue title="Evidence details" value={extraction.evidence_id} ltr />
      <CaseText>{extraction.authenticity_note}</CaseText>
      {extraction.warnings.map(warning => <CaseText key={warning}>{warning}</CaseText>)}
      {extraction.status === "failed" && <CaseText>Analysis failed.</CaseText>}
      {extraction.status !== "failed" && !extraction.fields.length && <CaseText>No fields were extracted.</CaseText>}
      {extraction.fields.map((field, index) => <View key={index} style={caseStyles.line}>
        <CaseText heading>{field.name}</CaseText>
        <CaseText raw>{field.corrected_value ?? field.value ?? text("No value recorded")}</CaseText>
        {!field.readable && <CaseText>Unreadable</CaseText>}
        <CaseText>{field.confidence}</CaseText>
        {field.review !== "proposed" || extraction.status === "failed" ? <CaseText>{field.review}</CaseText> : <>
          <CaseRow>
            <CaseButton label="Confirm" selected={fields[index]?.decision === "confirmed"} disabled={action.busy || !field.readable || !field.value}
              onPress={() => decide(index, "confirmed")} />
            <CaseButton label="Correct" selected={fields[index]?.decision === "corrected"} disabled={action.busy} onPress={() => decide(index, "corrected")} />
            <CaseButton label="Reject" selected={fields[index]?.decision === "rejected"} disabled={action.busy} onPress={() => decide(index, "rejected")} />
          </CaseRow>
          {fields[index]?.decision === "corrected" && <CaseInput label="Corrected value" value={fields[index]?.corrected_value ?? ""}
            maxLength={500} onChange={value => { if (!action.busy) decide(index, "corrected", value); }} />}
        </>}
      </View>)}
      {extraction.status === "proposed" && <CaseButton label="Save field decisions"
        disabled={action.busy || !changes.length || changes.some(field => field.decision === "corrected" && !field.corrected_value?.trim())}
        onPress={() => void action.run(signal => data.reviewExtraction(id, changes, signal), result => {
          setUpdated(result);
          setFields({});
        }, { retryable: true, conflict: () => { setUpdated(undefined); setFields({}); saved.refresh(); } })} />}
      <ActionState action={action} consent />
    </>}
  </View>;
}

function CitationList({ citations }: { citations: data.Citation[] }) {
  const { text } = useCaseLocale();
  return citations.length ? <>{citations.map((cite, index) => <View style={caseStyles.line} key={cite.source_id + index}>
    <CaseText raw>{cite.title}</CaseText>
    {cite.section_ref && <CaseText raw>{cite.section_ref}</CaseText>}
    <CaseValue title="Jurisdiction" value={text(cite.jurisdiction)} />
    <CaseText>{cite.verification_status}</CaseText>
    <CaseValue title="Effective date" value={cite.effective_date} date />
    <CaseValue title="Verified on" value={cite.last_verified} date />
    <CaseLink label="Source" url={safeHttps(cite.official_url)} />
  </View>)}</> : <CaseText>No verified legal references returned.</CaseText>;
}
function Facts({ title, facts }: { title: string; facts: data.Fact[] }) {
  const { language, text } = useCaseLocale();
  const { t } = useMoneyCopy();
  return facts.length > 0 && <>
    <CaseText heading>{title}</CaseText>
    {facts.map((fact, index) => {
      const separator = fact.key.indexOf(":");
      const key = separator < 0 ? fact.key : fact.key.slice(0, separator);
      const options = key === "employment_type" ? employmentTypes : key === "agreed_arrangement" ? arrangements : undefined;
      const option = options?.find(([code]) => code === fact.value)?.[1];
      let value = option ? t(option) : fact.value;
      if (key === "occupation") value = occupationLabel(value, language);
      if (key === "district") value = placeLabel(value, language);
      if (key === "province" || key === "payment_amount_kind") value = text(value);
      return <View style={caseStyles.line} key={fact.key + index}>
        <CaseValue title={text(key).replace(/ pkr$/, " (PKR)")} value={value}
          ltr={/^\d+(?:\.\d+)?$/.test(fact.value)} />
        {separator >= 0 && <CaseText raw ltr>{fact.key.slice(separator + 1)}</CaseText>}
        <CaseText>{fact.provenance}</CaseText>
        {fact.evidence_ids.length > 0 && <CaseValue title="Link evidence" value={fact.evidence_ids.join(", ")} ltr />}
      </View>;
    })}
  </>;
}
function Details({ title, values }: { title: string; values: string[] }) {
  return values.length > 0 && <><CaseText heading>{title}</CaseText>{values.map((value, index) => <CaseText key={index}>{value}</CaseText>)}</>;
}
const issueToPortal = (issue: data.Issue): data.PortalIssue =>
  issue === "unsafe_conditions" || issue === "harassment" || issue === "other" ? issue : "wages";
function useOperationKey() {
  const last = useRef<{ payload: string; key: string } | undefined>(undefined);
  return (body: object) => {
    const payload = JSON.stringify(body);
    if (last.current?.payload !== payload) last.current = { payload, key: newIdempotencyKey() };
    return last.current.key;
  };
}
function PrepareComplaint({ open }: { open: (id: string) => void }) {
  const { text, language } = useCaseLocale();
  const [issue, setIssue] = useState<data.Issue>("unpaid_wages");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [account, setAccount] = useState("");
  const [job, setJob] = useState("");
  const [evidence, setEvidence] = useState<string[]>([]);
  const [result, setResult] = useState<data.Investigation>();
  const [pdf, setPdf] = useState<data.PdfLanguage>(language === "en" ? "en" : "ur");
  const [authority, setAuthority] = useState<string>();
  const action = useCaseAction();
  const generate = useCaseAction();
  const investigationKey = useOperationKey();
  const generationKey = useOperationKey();
  const jobs = useResource("jobs", data.listJobs);
  const vault = useEvidencePages();
  const portals = useResource(result ? result.investigation_id + language : undefined,
    signal => data.listPortals(issueToPortal(result!.issue), result!.jurisdiction ?? undefined, language, signal));
  function change(apply: () => void) {
    if (action.busy || generate.busy) return;
    action.clear();
    setResult(undefined);
    setAuthority(undefined);
    generate.clear();
    apply();
  }
  function runInvestigation() {
    if (!validCaseDate(start) || !validCaseDate(end) || start > end || evidence.length > 50) {
      action.setError("Check the details and try again.");
      return;
    }
    const body: data.InvestigationRequest = { issue, start, end, ...(job && { employment_id: job }),
      ...(evidence.length && { evidence_ids: evidence }), ...(account.trim() && { user_account: account.trim() }) };
    const key = investigationKey(body);
    void action.run(signal => data.investigate(body, key, signal), setResult, { retryable: true });
  }
  return <>
    <CaseCard>
      <CaseText heading>Prepare complaint</CaseText>
      <CaseText>Issue</CaseText>
      <Choices options={data.issues} value={issue} disabled={action.busy || generate.busy} onChange={value => change(() => setIssue(value))} />
      <CaseInput label="Start date (YYYY-MM-DD)" value={start} ltr onChange={value => change(() => setStart(value))} maxLength={10} />
      <CaseInput label="End date (YYYY-MM-DD)" value={end} ltr onChange={value => change(() => setEnd(value))} maxLength={10} />
      <CaseInput label="Your account of what happened" value={account} multi onChange={value => change(() => setAccount(value))} maxLength={2000} />
      <VoiceInput key={language} onText={value => change(() => setAccount(value.slice(0, 2000)))} />
      <CaseText>Job</CaseText>
      <CaseRow>
        <CaseButton label="Use the main job" selected={!job} onPress={() => change(() => setJob(""))} />
        {jobs.value?.map(row => <CaseButton raw key={row.employment_id} label={row.employer_name ?? (occupationLabel(row.occupation ?? "", language) || row.employment_id)}
          selected={job === row.employment_id} onPress={() => change(() => setJob(row.employment_id))} />)}
      </CaseRow>
      <RequestState busy={jobs.busy} error={jobs.error} retry={jobs.refresh} />
      <CaseText>Link evidence</CaseText>
      <CaseText>Use evidence already linked to wage records when none is selected.</CaseText>
      <EvidenceChoices items={vault.items} selected={evidence} onChange={items => change(() => setEvidence(items))} />
      <EvidencePager vault={vault} />
      <CaseButton label="Investigate" disabled={!start || !end || action.busy || generate.busy} onPress={runInvestigation} />
      <ActionState action={action} consent />
    </CaseCard>
    {result && <CaseCard>
      <CaseText heading>Investigation findings</CaseText>
      <CaseValue title="Your account of what happened" value={result.user_account} />
      <Facts title="Confirmed findings" facts={result.confirmed} />
      <Facts title="Reported or unverified" facts={result.unverified} />
      <Facts title="Calculations" facts={result.calculations} />
      {result.outstanding_pkr == null ? <CaseText>Outstanding amount is unavailable for this period.</CaseText> :
        <CaseValue title="Outstanding amount (PKR)" value={result.outstanding_pkr} ltr />}
      <CaseValue title="Link evidence" value={result.evidence_ids.join(", ")} ltr />
      <Details title="Missing evidence" values={result.missing_evidence} />
      <Details title="Uncertainties" values={result.uncertainties} />
      <Details title="Next steps" values={result.next_steps} />
      <Details title="Assessment concerns" values={result.assessment_concerns.map(concern => text(concern.message_key) +
        (concern.amount_pkr == null ? "" : " · " + concern.amount_pkr + " PKR"))} />
      <CaseText heading>Legal references</CaseText>
      <CitationList citations={result.legal_references} />
      <CaseText>PDF language</CaseText>
      <PdfChoices value={pdf} onChange={value => { setPdf(value); generate.clear(); }} disabled={generate.busy} />
      <CaseText>Verified authority</CaseText>
      <RequestState busy={portals.busy} error={portals.error} retry={portals.refresh} />
      <CaseRow>
        <CaseButton label="Use suggested authority" selected={!authority} onPress={() => { setAuthority(undefined); generate.clear(); }} disabled={generate.busy} />
        {portals.value?.portals.map(option => <CaseButton key={option.authority.authority_id} raw label={option.name} selected={authority === option.authority.authority_id}
          onPress={() => { setAuthority(option.authority.authority_id); generate.clear(); }} disabled={generate.busy} />)}
      </CaseRow>
      <CaseButton label="Generate draft" disabled={generate.busy || action.busy} onPress={() => {
        const body = { investigation_id: result.investigation_id, language: pdf, ...(authority && { authority_id: authority }) };
        const key = generationKey(body);
        void generate.run(signal => data.generateComplaint(body, key, signal), value => open(value.complaint_id), { retryable: true });
      }} />
      <ActionState action={generate} consent />
    </CaseCard>}
  </>;
}
function PdfChoices({ value, onChange, disabled }: { value: data.PdfLanguage; onChange: (value: data.PdfLanguage) => void; disabled?: boolean }) {
  return <CaseRow>
    <CaseButton label="English" selected={value === "en"} onPress={() => onChange("en")} disabled={disabled} />
    <CaseButton label="Urdu" selected={value === "ur"} onPress={() => onChange("ur")} disabled={disabled} />
  </CaseRow>;
}

function AuthorityDetails({ option, authority }: { option?: data.PortalOption; authority: data.Authority }) {
  const { language, text } = useCaseLocale();
  if (authority.verification_status !== "verified" || authority.emergency) return null;
  return <View style={caseStyles.line}>
    <CaseText heading raw>{text((language === "ur" ? authority.name_ur : undefined) || option?.name || authority.name)}</CaseText>
    <CaseValue title="Verified on" value={authority.last_verified} date />
    {authority.address && <CaseText raw>{placeLabel(authority.address, language)}</CaseText>}
    {authority.phone && <CaseLink raw label={authority.phone} url={phoneUrl(authority.phone)} />}
    <CaseLink label="Source" url={safeHttps(authority.source_url)} />
    {option?.steps.map((step, index) => <CaseText key={index}>{step}</CaseText>)}
    {option?.note && <CaseText>{option.note}</CaseText>}
  </View>;
}
function PortalDirectory() {
  const { language } = useCaseLocale();
  const [issue, setIssue] = useState<data.PortalIssue>("wages");
  const [jurisdiction, setJurisdiction] = useState<data.Jurisdiction>();
  const portals = useResource(issue + "/" + jurisdiction + "/" + language,
    signal => data.listPortals(issue, jurisdiction, language, signal));
  const options = [...(portals.value?.portals ?? []), ...(portals.value?.other_contacts ?? [])]
    .filter(option => option.authority.verification_status === "verified" && !option.authority.emergency);
  return <CaseCard>
    <CaseText heading>Official portals</CaseText>
    <CaseText>Issue</CaseText>
    <Choices options={data.portalIssues} value={issue} onChange={setIssue} />
    <CaseText>Jurisdiction</CaseText>
    <CaseButton label="Any jurisdiction" selected={!jurisdiction} onPress={() => setJurisdiction(undefined)} />
    <Choices options={data.jurisdictions} value={jurisdiction ?? "federal"} onChange={setJurisdiction} />
    <RequestState busy={portals.busy} error={portals.error} retry={portals.refresh} />
    {portals.value && !options.length && <CaseText>No verified destinations match this search.</CaseText>}
    {options.map(option => <View key={option.authority.authority_id} style={caseStyles.card}>
      <AuthorityDetails authority={option.authority} option={option} />
      <CaseLink label="Open official portal" url={safePortal(option.authority.portal_url)} />
    </View>)}
  </CaseCard>;
}
const documentFields = [
  ["worker_name", "Worker name", 120], ["worker_contact", "Worker contact", 120],
  ["employer_name", "Employer name", 160], ["employer_address", "Employer address", 300],
  ["description", "Description", 4000], ["requested_resolution", "Requested resolution", 1000],
] as const;
type Editable = Pick<data.ComplaintVersion["content"], typeof documentFields[number][0] | "evidence_ids" | "language">;
function ComplaintEditor({ content, onSave, onCancel, busy }: {
  content: data.ComplaintVersion["content"]; onSave: (body: data.ComplaintEdit) => void; onCancel: () => void; busy: boolean;
}) {
  const [value, setValue] = useState<Editable>(content);
  const vault = useEvidencePages();
  const { text } = useCaseLocale();
  const changes: data.ComplaintEdit = {};
  // Only changed fields go to the server, so reported data and legal facts remain bound to their source.
  for (const [field] of documentFields) {
    if (value[field] !== content[field]) Object.assign(changes, { [field]: value[field] });
  }
  if (value.language !== content.language) changes.language = value.language;
  if (value.evidence_ids !== content.evidence_ids) changes.evidence_ids = value.evidence_ids;
  const evidenceChoices = [
    ...vault.items,
    ...content.evidence_ids.filter(id => !vault.items.some(item => item.evidence_id === id)).map(evidence_id => ({ evidence_id, title: evidence_id })),
  ];
  return <>
    {documentFields.map(([field, label, limit]) => <CaseInput key={field} label={label} value={value[field] ?? ""}
      maxLength={limit} multi={limit >= 1000} onChange={input => {
        if (!busy) setValue(previous => ({ ...previous, [field]: input }));
      }} />)}
    <CaseText>PDF language</CaseText>
    <PdfChoices value={value.language} onChange={language => setValue(previous => ({ ...previous, language }))} disabled={busy} />
    <CaseText>Link evidence</CaseText>
    <CaseRow>{evidenceChoices.map(item => <CaseButton raw key={item.evidence_id}
      label={item.title ?? ("category" in item ? text(item.category) + " " : "") + item.evidence_id} disabled={busy}
      selected={value.evidence_ids.includes(item.evidence_id)} onPress={() => setValue(previous => ({
        ...previous, evidence_ids: previous.evidence_ids.includes(item.evidence_id)
          ? previous.evidence_ids.filter(id => id !== item.evidence_id) : [...previous.evidence_ids, item.evidence_id],
      }))} />)}</CaseRow>
    <EvidencePager vault={vault} />
    <CaseRow>
      <CaseButton label="Save edits" disabled={busy || !Object.keys(changes).length || value.evidence_ids.length > 50}
        onPress={() => onSave(changes)} />
      <CaseButton label="Cancel" disabled={busy} onPress={onCancel} />
    </CaseRow>
  </>;
}
function ComplaintHandoff({ complaint, version, onUpdate }: {
  complaint: data.Complaint; version: data.ComplaintVersion; onUpdate: (value: data.Complaint) => void;
}) {
  const action = useCaseAction();
  const { language } = useCaseLocale();
  const [official, setOfficial] = useState("");
  const [opened, setOpened] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const isSubmitted = complaint.submitted_version != null;
  const authority = complaint.authority?.verification_status === "verified" ? complaint.authority : undefined;
  const portal = authority && !authority.emergency && safePortal(authority.portal_url) || undefined;
  const options = useResource(authority ? authority.authority_id + language + version.version : undefined,
    signal => data.listPortals(issueToPortal(version.content.issue), undefined, language, signal));
  const option = [...(options.value?.portals ?? []), ...(options.value?.other_contacts ?? [])]
    .find(item => item.authority.authority_id === authority?.authority_id);
  const binding = { version: version.version, content_sha256: version.content_sha256,
    ...(version.content.authority_id ? { authority_id: version.content.authority_id } : {}) };
  function handoff(actionName: data.Handoff["action"]) {
    void action.run(signal => data.handoffComplaint(complaint.complaint_id, { ...binding, action: actionName }, signal),
      value => { onUpdate(value); setConfirm(false); setOpened(false); }, { retryable: true });
  }
  return <CaseCard>
    <CaseText heading>Verified authority</CaseText>
    {authority && <AuthorityDetails authority={authority} option={option} />}
    <RequestState busy={options.busy} error={options.error} retry={options.refresh} />
    {!portal && <CaseText>No verified portal is available for this complaint.</CaseText>}
    <CaseText>Submit the complaint yourself on the official portal. Share documents there only if you choose.</CaseText>
    {portal && <CaseButton label="Open official portal" disabled={action.busy}
      onPress={() => void action.run(() => Linking.openURL(portal), () => setOpened(true))} />}
    {opened && !isSubmitted && complaint.status !== "portal_opened" &&
      <CaseButton label="I opened the portal" disabled={action.busy} onPress={() => handoff("portal_opened")} />}
    {!isSubmitted && complaint.status !== "closed" && (confirm ? <CaseRow>
      <CaseButton label="Confirm" disabled={action.busy} onPress={() => handoff("submission_confirmed_by_user")} />
      <CaseButton label="Cancel" disabled={action.busy} onPress={() => { setConfirm(false); action.clear(); }} />
    </CaseRow> : <CaseButton label="I submitted the complaint myself" disabled={action.busy} onPress={() => setConfirm(true)} />)}
    {isSubmitted && <>
      <CaseValue title="Official reference" value={complaint.official_reference} ltr />
      {complaint.status !== "closed" && !complaint.official_reference && <>
        <CaseInput label="Official reference" value={official} maxLength={80} ltr onChange={value => {
          if (!action.busy) { setOfficial(value); action.clear(); }
        }} />
        <CaseButton label="Save official reference" disabled={action.busy || !official.trim()} onPress={() =>
          void action.run(signal => data.recordReference(complaint.complaint_id, { ...binding, official_reference: official.trim() }, signal),
            value => { onUpdate(value); setOfficial(""); }, { retryable: true })} />
      </>}
    </>}
    <ActionState action={action} />
  </CaseCard>;
}
export function ComplaintRecord({ id, onUpdate }: { id: string; onUpdate?: () => void }) {
  const { language, text } = useCaseLocale();
  const complaint = useResource(id, signal => data.getComplaint(id, signal));
  const [updated, setUpdated] = useState<data.Complaint>();
  const [editing, setEditing] = useState(false);
  const [review, setReview] = useState(false);
  const [explanationVersion, setExplanationVersion] = useState<number>();
  const action = useCaseAction();
  const download = useCaseAction();
  const value = updated ?? complaint.value;
  const current = value?.versions.find(version => version.version === value.current_version);
  const approved = value?.approval?.version === current?.version && value?.approval?.content_sha256 === current?.content_sha256;
  const namesMissing = current && !(current.content.worker_name.trim() && current.content.employer_name.trim());
  const tracked = value?.versions.find(version => version.version === value.submitted_version) ?? (approved ? current : undefined);
  const explanation = useResource(explanationVersion !== undefined && explanationVersion === current?.version
    ? `${id}:${explanationVersion}:${language}` : undefined,
    signal => data.complaintExplanation(id, explanationVersion!, language, signal));
  const shownExplanation = explanation.value?.language === language ? explanation.value : undefined;
  function revalidate() {
    setReview(false);
    setEditing(false);
    setExplanationVersion(undefined);
    setUpdated(undefined);
    complaint.refresh();
  }
  return <>
    <CaseCard>
      <CaseText heading>Current complaint</CaseText>
      <RequestState busy={complaint.busy} error={complaint.error} retry={complaint.refresh} />
      {value && current && <>
        <CaseValue title="Complaint version" value={current.version} ltr />
        <CaseText>{value.status}</CaseText>
        <CaseValue title="Case reference" value={value.case_id} ltr />
        <CaseValue title="PDF language" value={text(current.content.language === "en" ? "English" : "Urdu")} />
        {editing ? <ComplaintEditor key={current.version} content={current.content} busy={action.busy}
          onCancel={() => { setEditing(false); action.clear(); }}
          onSave={changes => void action.run(signal => data.editComplaint(id, value.version_lock, changes, signal), () => {
            revalidate();
          }, { conflict: revalidate })} /> : <>
          <CaseText heading>Draft content</CaseText>
          <CaseValue title="Issue" value={translate(caseIssueKey(current.content.issue), language)} />
          {documentFields.map(([key, title]) => <CaseValue key={key} title={title} value={current.content[key]} />)}
          <Facts title="Employment summary" facts={current.content.employment_summary} />
          <Facts title="Relevant dates" facts={current.content.relevant_dates} />
          <Facts title="Calculations" facts={current.content.calculations} />
          <Facts title="Payment history" facts={current.content.payment_history} />
          <CaseValue title="Link evidence" value={current.content.evidence_ids.join(", ")} ltr />
          <CaseText heading>Legal references</CaseText>
          <CitationList citations={current.content.legal_references} />
          {namesMissing && <CaseText>Add the worker and employer names before approval.</CaseText>}
          <CaseRow>
            <CaseButton label="Edit draft" disabled={action.busy || value.status === "closed"} onPress={() => {
              setReview(false); action.clear(); setEditing(true);
            }} />
            {!approved && value.status !== "closed" && <CaseButton label="Review this version" disabled={action.busy || namesMissing}
              selected={review} onPress={() => { action.clear(); setReview(true); }} />}
          </CaseRow>
          {review && !approved && <CaseRow>
            <CaseButton label="I approve this exact version" disabled={action.busy} onPress={() =>
              void action.run(signal => data.approveComplaint(id, { version: current.version, content_sha256: current.content_sha256 }, signal),
                result => { setUpdated(result); setReview(false); onUpdate?.(); }, { retryable: true, conflict: revalidate })} />
            <CaseButton label="Cancel" disabled={action.busy} onPress={() => { setReview(false); action.clear(); }} />
          </CaseRow>}
        </>}
        <CaseRow>
          <CaseButton label="Download complaint PDF" icon="download" disabled={download.busy} onPress={() =>
            void download.run(async signal => saveDownload(
              await data.complaintPdf(id, current.version, signal), "haqmera-complaint.pdf", signal), () => {}, { retryable: true })} />
          <CaseButton label="Read explanation" disabled={explanation.busy} onPress={() => {
            if (explanationVersion === current.version) explanation.refresh();
            else setExplanationVersion(current.version);
          }} />
          <CaseButton label="Refresh" disabled={action.busy || download.busy} onPress={() => {
            action.clear(); download.clear(); revalidate();
          }} />
        </CaseRow>
        {shownExplanation && <CaseValue title="Explanation" value={shownExplanation.text} />}
        <RequestState busy={explanation.busy} error={explanation.error} retry={explanation.refresh} />
        <ActionState action={download} />
      </>}
      <ActionState action={action} consent />
    </CaseCard>
    {value && tracked && <ComplaintHandoff key={tracked.version} complaint={value} version={tracked} onUpdate={result => { setUpdated(result); onUpdate?.(); }} />}
  </>;
}
function SavedComplaints({ open }: { open: (id: string) => void }) {
  const { language, text } = useCaseLocale();
  const list = useResource("complaints", data.listComplaints);
  return <CaseCard>
    <CaseText heading>Saved complaints</CaseText>
    <CaseButton label="Refresh" disabled={list.busy} onPress={list.refresh} />
    <RequestState busy={list.busy} error={list.error} retry={list.refresh} />
    {list.value?.length === 0 && <CaseText>No saved complaints yet.</CaseText>}
    {list.value?.map(complaint => {
      const version = complaint.versions.find(row => row.version === complaint.current_version);
      const label = (version ? translate(caseIssueKey(version.content.issue), language) + " · " : "") + text(complaint.status) + " · " + complaint.complaint_id;
      return <CaseButton key={complaint.complaint_id} raw label={label} onPress={() => open(complaint.complaint_id)} />;
    })}
  </CaseCard>;
}

export type ComplaintsProps = { height: number; onBack: () => void; onVoice: () => void; caseId?: string; complaintId?: string };
const sections = ["Evidence vault", "Prepare complaint", "Saved complaints", "Official portals"] as const;
const sectionIcons: Record<typeof sections[number], IconName> = {
  "Evidence vault": "shield-lock-outline", "Prepare complaint": "file-document-edit-outline",
  "Saved complaints": "folder-outline", "Official portals": "bank-outline",
};
export function ComplaintsPage({ height, onBack, caseId, complaintId }: ComplaintsProps) {
  const [section, setSection] = useState<typeof sections[number]>("Evidence vault");
  const [selected, setSelected] = useState(complaintId);
  const related = useResource(!complaintId ? caseId : undefined, signal => data.getCase(caseId!, signal));
  const active = selected ?? (section === "Evidence vault" ? related.value?.complaint_id : undefined);
  const h = height / 600;
  return <CaseFrame height={height} onBack={onBack} art="cases" icon="file-document-outline" titleSize={19}
    title="Complaint & Evidence Centre" subtitle="Upload evidence, prepare complaints and find official portals.">
    <View style={[frame.row, { top: 152 * h, height: 65 * h }]}>
      {sections.map(option => <CaseTile key={option} label={option} icon={sectionIcons[option]}
        selected={!active && option === section} onPress={() => { setSection(option); setSelected(undefined); }} />)}
    </View>
    <CaseBody top={228 * h}>
      <RequestState busy={related.busy} error={related.error} retry={related.refresh} />
      {active ? <ComplaintRecord key={active} id={active} /> :
        section === "Evidence vault" ? <EvidenceVault /> :
        section === "Prepare complaint" ? <PrepareComplaint open={setSelected} /> :
        section === "Saved complaints" ? <SavedComplaints open={setSelected} /> : <PortalDirectory />}
      <View style={[caseStyles.card, { flexDirection: "row", alignItems: "center", gap: 8, backgroundColor: "#fff4e9" }]}>
        <Icon name="information" size={23} color="#058318" />
        <View style={{ flex: 1 }}><CaseText>Your evidence stays private until you choose to use it.</CaseText></View>
        <Icon name="gavel" size={27} color="#864620" />
      </View>
    </CaseBody>
  </CaseFrame>;
}
