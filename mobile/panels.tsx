import React, { useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  KeyboardAvoidingView,
  Linking,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  TextInput,
  View,
} from "react-native";
import * as Speech from "expo-speech";
import { arabicFont, Icon, Label, Tap } from "./ui";
import { formatDate, formatNumber, isolateNumber, translate, useLocale, type Locale } from "./locale";
import { occupationLabel, placeLabel } from "./copy";
import { useWorkspace } from "./workspace";
import {
  validDate,
  localToday,
  normalizeDigits,
} from "./model";
import type { PageAction } from "./pages";
import { downloadPrivate, forgetFiles, pickReceipt, receiptForm, viewFile, type ReceiptFile } from "./device";
import * as api from "./api/money";
import { ApiError, newIdempotencyKey } from "./api/client";
import { useAuth } from "./api/session";
export type Workflow =
  | MoneyWorkflow
  | { kind: "entry"; id?: string; paid?: string }
  | { kind: "caseNew" }
  | { kind: "caseList" }
  | { kind: "caseDetails"; id: string }
  | { kind: "reference"; id: string }
  | { kind: "followup"; id: string }
  | { kind: "destination" }
  | {
      kind: "info";
      title: string;
      body: string | string[];
      action?: PageAction;
      actionLabel?: string;
    };
type Props = {
  panel: Workflow;
  destination: string;
  onDestination: (v: string) => void;
  onClose: () => void;
  onAction: (action: PageAction, id?: string) => void;
  onReset: (empty: boolean) => void;
};
const titles: Record<Exclude<Workflow["kind"], "info" | "money" | "entry">, string> = {
  caseNew: "Open Case",
  caseList: "My Cases",
  caseDetails: "My Cases",
  reference: "Official reference",
  followup: "Prepare Follow-up",
  destination: "Search destination",
};
export function WorkflowPanel(props: Props) {
  const { panel } = props;
  if (panel.kind === "money") return <MoneyPanel key={panel.section + (panel.id ?? "")} panel={panel} onClose={props.onClose} />;
  if (panel.kind === "entry") return <MoneyPanel panel={{ kind: "money", section: "record", id: panel.id, paid: panel.paid }} onClose={props.onClose} />;
  return <LegacyPanel {...props} panel={panel} />;
}

function LegacyPanel({
  panel,
  destination,
  onDestination,
  onClose,
  onAction,
}: Props & { panel: Exclude<Workflow, MoneyWorkflow | { kind: "entry"; id?: string; paid?: string }> }) {
  const { locale } = useLocale();
  const T = (s: string) => translate(s, locale);
  const w = useWorkspace();
  const c = "id" in panel ? w.cases.find((c) => c.id === panel.id) : undefined;
  const [date, setDate] = useState(c?.followUp || localToday());
  const [title, setTitle] = useState(c?.title ?? "");
  const [details, setDetails] = useState(c?.details ?? "");
  const [reference, setReference] = useState(c?.officialReference ?? "");
  const [query, setQuery] = useState(destination);
  const [error, setError] = useState("");
  function saveCase() {
    if (!title.trim() || !details.trim()) {
      setError("Complete the case title and details.");
      return;
    }
    const id = `case-${Date.now()}`;
    w.setCases((v) => [
      {
        id,
        createdDate: localToday(),
        reference: `HM-LOCAL-${String(v.length + 1).padStart(4, "0")}`,
        title: title.trim(),
        details: details.trim(),
        status: "draft",
        officialReference: "",
        followUp: "",
      },
      ...v,
    ]);
    w.setCaseId(id);
    onClose();
  }
  const textField = (
    label: string,
    value: string,
    onChange: (v: string) => void,
    numeric = false,
    multiline = false,
  ) => (
    <View style={q.group}>
      <Label style={q.inputLabel}>{label}</Label>
      <TextInput
        accessibilityLabel={T(label)}
        style={[
          q.input,
          locale !== "en" &&
            !numeric && {
              fontFamily: arabicFont(),
              writingDirection: "rtl",
              textAlign: "right",
            },
          multiline && { minHeight: 85, textAlignVertical: "top" },
        ]}
        value={value}
        onChangeText={onChange}
        multiline={multiline}
        keyboardType={numeric ? "decimal-pad" : "default"}
        maxLength={multiline ? 1000 : 120}
      />
    </View>
  );
  const button = (label: string, onPress: () => void, danger = false) => (
    <Tap
      key={label}
      label={label}
      onPress={onPress}
      style={[q.button, danger && { backgroundColor: "#c52b22" }]}
    >
      <Label style={q.buttonText}>{label}</Label>
    </Tap>
  );
  return (
    <Modal visible transparent animationType="fade" onRequestClose={onClose}>
      <KeyboardAvoidingView
        style={q.root}
        behavior={Platform.OS === "ios" ? "padding" : undefined}
      >
        <Pressable
          accessibilityLabel={T("Close dialog")}
          onPress={onClose}
          style={q.backdrop}
        />
        <View accessibilityViewIsModal style={q.sheet}>
          <View style={q.header}>
            <Label style={q.title}>
              {panel.kind === "info"
                ? panel.title
                : titles[panel.kind]}
            </Label>
            <Tap label="Close" onPress={onClose}>
              <Icon name="close" size={24} />
            </Tap>
          </View>
          <ScrollView
            keyboardShouldPersistTaps="handled"
            style={{ maxHeight: 470 }}
            contentContainerStyle={{ paddingBottom: 8 }}
          >
            {panel.kind === "caseNew" && (
              <>
                {textField("Case title", title, setTitle)}
                {textField("Case details", details, setDetails, false, true)}
                <Label style={q.note}>
                  This saves a local draft. It does not file an official
                  complaint.
                </Label>
                {button("Save Case Draft", saveCase)}
              </>
            )}
            {panel.kind === "caseList" && (
              <>
                {w.cases.map((c) => (
                  <Tap
                    key={c.id}
                    label={c.reference}
                    onPress={() => {
                      w.setCaseId(c.id);
                      onAction("caseDetails", c.id);
                    }}
                    style={q.listRow}
                  >
                    <View style={{ flex: 1 }}>
                      <Label style={q.body}>{c.title}</Label>
                      <Label translateContent={false} style={q.note}>
                        {c.reference}
                      </Label>
                    </View>
                    <Icon name="chevron-right" />
                  </Tap>
                ))}
                {w.cases.length === 0 && (
                  <Label style={q.body}>
                    No cases yet. Open a local draft to begin.
                  </Label>
                )}
                {button("Open Case", () => onAction("openCase"))}
              </>
            )}
            {panel.kind === "caseDetails" && c && (
              <>
                {textField("Case title", title, setTitle)}
                {textField("Case details", details, setDetails, false, true)}
                {button("Save Case Changes", () => {
                  if (!title.trim() || !details.trim()) {
                    setError("Complete the case title and details.");
                    return;
                  }
                  w.setCases((v) =>
                    v.map((item) =>
                      item.id === c.id
                        ? {
                            ...item,
                            title: title.trim(),
                            details: details.trim(),
                          }
                        : item,
                    ),
                  );
                  onClose();
                })}
                <Label style={q.inputLabel}>Case status</Label>
                {(["draft", "review", "action", "resolved"] as const).map(
                  (status) =>
                    button(
                      {
                        draft: "Local draft",
                        review: "Under Review",
                        action: "Action Required",
                        resolved: "Resolved",
                      }[status],
                      () => {
                        w.setCases((v) =>
                          v.map((item) =>
                            item.id === c.id ? { ...item, status } : item,
                          ),
                        );
                        onClose();
                      },
                    ),
                )}
                <Label translateContent={false} style={q.note}>
                  {c.reference}
                </Label>
                <Label style={q.body}>{c.details}</Label>
                <Label style={q.inputLabel}>Official reference</Label>
                <Label translateContent={false} style={q.body}>
                  {c.officialReference || T("Not provided")}
                </Label>
                <Label style={q.inputLabel}>Follow-up date</Label>
                <Label translateContent={false} style={q.body}>
                  {c.followUp || T("Not provided")}
                </Label>
                <Label style={q.inputLabel}>Attachments</Label>
                {w.attachments
                  .filter((a) => a.caseId === c.id)
                  .map((a) => (
                    <Label key={a.id} translateContent={false} style={q.body}>
                      {a.name}
                    </Label>
                  ))}
                {!w.attachments.some((a) => a.caseId === c.id) && (
                  <Label style={q.note}>No attachments yet.</Label>
                )}
                {button("Add Evidence", () => onAction("evidence", c.id))}
                {button("Add Official Reference", () =>
                  onAction("reference", c.id),
                )}
                {button("Prepare Follow-up", () => onAction("followup", c.id))}
              </>
            )}
            {panel.kind === "reference" && (
              <>
                {textField("Official reference", reference, setReference)}
                <Label style={q.note}>
                  Only add a reference issued to you by the relevant authority.
                </Label>
                {button("Save Reference", () => {
                  if (!reference.trim()) {
                    setError("Enter the reference number.");
                    return;
                  }
                  w.setCases((v) =>
                    v.map((item) =>
                      item.id === panel.id
                        ? { ...item, officialReference: reference.trim() }
                        : item,
                    ),
                  );
                  onClose();
                })}
              </>
            )}
            {panel.kind === "followup" && (
              <>
                {textField("Follow-up date", date, setDate)}
                <Label style={q.note}>Date format: YYYY-MM-DD</Label>
                {button("Save Follow-up", () => {
                  if (!validDate(date)) {
                    setError("Enter a real date in YYYY-MM-DD format.");
                    return;
                  }
                  w.setCases((v) =>
                    v.map((item) =>
                      item.id === panel.id ? { ...item, followUp: date } : item,
                    ),
                  );
                  onClose();
                })}
              </>
            )}
            {panel.kind === "destination" && (
              <>
                {textField("Destination", query, setQuery)}
                {button("Confirm", () => {
                  if (!query.trim()) {
                    setError("Destination");
                    return;
                  }
                  onDestination(query.trim());
                  onClose();
                })}
              </>
            )}
            {panel.kind === "info" && (
              <>
                <Label translateContent={false} style={q.body}>
                  {Array.isArray(panel.body) ? panel.body.map(T).join("\n") : T(panel.body)}
                </Label>
                {panel.action &&
                  button(panel.actionLabel ?? "Confirm", () =>
                    onAction(panel.action!),
                  )}
                {button("Got it", onClose)}
              </>
            )}
            {!!error && (
              <Label accessibilityRole="alert" style={q.error}>
                {error}
              </Label>
            )}
          </ScrollView>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}
const q = StyleSheet.create({
  root: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    padding: 20,
  },
  backdrop: {
    position: "absolute",
    left: 0,
    right: 0,
    top: 0,
    bottom: 0,
    backgroundColor: "#002d20a8",
  },
  sheet: {
    width: "100%",
    maxWidth: 460,
    maxHeight: "94%",
    borderRadius: 24,
    backgroundColor: "#fffaf4",
    padding: 21,
    boxShadow: "0px 10px 40px #132d2055",
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    marginBottom: 15,
  },
  title: { fontFamily: "Inter_700Bold", fontSize: 20, flex: 1 },
  closeButton: { width: 44, height: 44, alignItems: "center", justifyContent: "center" },
  body: { fontSize: 14, lineHeight: 21, marginBottom: 7 },
  note: { fontSize: 11.5, lineHeight: 17, color: "#5f6b60", marginBottom: 8 },
  group: { marginBottom: 12 },
  inputLabel: {
    fontFamily: "Inter_600SemiBold",
    fontSize: 12.5,
    marginBottom: 5,
    marginTop: 4,
  },
  input: {
    fontFamily: "Inter_400Regular",
    fontSize: 15,
    color: "#06351d",
    borderWidth: 1,
    borderColor: "#bfccb9",
    borderRadius: 11,
    padding: 12,
    backgroundColor: "white",
  },
  button: {
    minWidth: 48,
    minHeight: 48,
    padding: 13,
    borderRadius: 15,
    backgroundColor: "#03632c",
    alignItems: "center",
    marginTop: 10,
  },
  buttonText: { fontFamily: "Inter_600SemiBold", fontSize: 14, color: "white" },
  moneyInline: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 8 },
  moneyDetail: { paddingVertical: 4, borderBottomWidth: 1, borderBottomColor: "#dce9d5" },
  switchRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingVertical: 12,
  },
  listRow: {
    paddingVertical: 12,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
    borderBottomWidth: 1,
    borderColor: "#e1e7dc",
  },
  error: { fontSize: 13, color: "#bd281c", marginTop: 12 },
  contract: {
    fontSize: 13,
    lineHeight: 20,
    padding: 12,
    borderWidth: 1,
    borderColor: "#d5dfcd",
    borderRadius: 10,
    marginTop: 12,
    backgroundColor: "white",
  },
});

// Native review is pending for the Urdu and Shahmukhi Punjabi money copy.
const moneyCopy: Record<string, [ur: string, pa: string]> = {
  "HaqDiary": ["حق ڈائری", "حق ڈائری"],
  "Your Wage & Work Record": ["آپ کی اجرت اور کام کا ریکارڈ", "تہاڈی مزدوری تے کم دا ریکارڈ"],
  "Worker Rights & Employment": ["مزدور کے حقوق اور ملازمت", "مزدور دے حق تے نوکری"],
  "Know your rights, wages and safe working conditions.": ["اپنے حقوق، اجرت اور کام کی حفاظت کے بارے میں جانیں۔", "اپنے حق، مزدوری تے کم دی راکھی بارے جانو۔"],
  "Profile & Settings": ["پروفائل اور ترتیبات", "پروفائل تے ترتیباں"],
  "Manage your information, language, voice, privacy and app preferences.": ["اپنی معلومات، زبان، آواز اور رازداری کی ترتیبات بدلیں۔", "اپنی معلومات، بولی، آواز تے رازداری دیاں ترتیباں بدلو۔"],
  "Go back": ["واپس جائیں", "پچھے جاؤ"],
  "Notifications": ["اطلاعات", "اطلاواں"],
  "Daily Record": ["روزانہ ریکارڈ", "روز دا ریکارڈ"],
  "Attendance": ["حاضری", "حاضری"],
  "Monthly Earnings": ["ماہانہ آمدنی", "مہینے دی کمائی"],
  "Choose month": ["مہینہ منتخب کریں", "مہینہ چنو"],
  "Month (YYYY-MM)": ["مہینہ (YYYY-MM)", "مہینہ (YYYY-MM)"],
  "Recent Records": ["حالیہ ریکارڈ", "تازہ ریکارڈ"],
  "All Records": ["تمام ریکارڈ", "سارا ریکارڈ"],
  "View All": ["سب دیکھیں", "سارے ویکھو"],
  "Add Payment": ["ادائیگی درج کریں", "ادائیگی لکھو"],
  "Add Attendance": ["حاضری درج کریں", "حاضری لکھو"],
  "Edit Record": ["ریکارڈ بدلیں", "ریکارڈ بدلو"],
  "Upload Receipt": ["رسید اپ لوڈ کریں", "رسید اپ لوڈ کرو"],
  "Download Report": ["رپورٹ ڈاؤن لوڈ کریں", "رپورٹ ڈاؤن لوڈ کرو"],
  "Speak to HaqMera": ["حق میرا سے بات کریں", "حق میرا نال گل کرو"],
  "Ask About My Rights": ["اپنے حقوق کے بارے میں پوچھیں", "اپنے حقاں بارے پچھو"],
  "Agreed": ["طے شدہ", "طے ہویا"],
  "Received": ["وصول شدہ", "ملے"],
  "Outstanding": ["بقایا", "بقایا"],
  "Underpayment": ["کم ادائیگی", "گھٹ ادائیگی"],
  "Contractual totals": ["معاہدے کے مطابق حساب", "معاہدے مطابق حساب"],
  "Older wage entries for all jobs": ["تمام ملازمتوں کی پرانی اجرت", "ساریاں نوکریاں دی پرانی اجرت"],
  "Days worked": ["کام کے دن", "کم دے دن"],
  "Hours worked": ["کام کے گھنٹے", "کم دے گھنٹے"],
  "Overtime hours": ["اوور ٹائم کے گھنٹے", "اوور ٹائم دے گھنٹے"],
  "Deductions": ["کٹوتیاں", "کٹوتیاں"],
  "Advances": ["پیشگی ادائیگیاں", "پیشگی ادائیگیاں"],
  "No records for this period.": ["اس مدت کا کوئی ریکارڈ نہیں۔", "ایس مدت دا کوئی ریکارڈ نئیں۔"],
  "No ledger data for this period.": ["اس مدت کے حساب کا کوئی ریکارڈ نہیں۔", "ایس مدت دے حساب دا کوئی ریکارڈ نئیں۔"],
  "Some inputs are missing. A complete balance is unavailable.": ["کچھ معلومات باقی ہیں۔ مکمل حساب دستیاب نہیں۔", "کجھ معلومات رہ گیاں نیں۔ پورا حساب دستیاب نئیں۔"],
  "Wage discrepancies": ["اجرت کے فرق", "اجرت دے فرق"],
  "Wage alerts": ["اجرت کے انتباہات", "مزدوری دیاں خبرداریاں"],
  "No discrepancies for this period.": ["اس مدت میں اجرت کا کوئی فرق درج نہیں۔", "ایس مدت وچ اجرت دا کوئی فرق درج نئیں۔"],
  "No active or read wage alerts.": ["کوئی فعال یا پڑھی ہوئی اجرت کی اطلاع نہیں۔", "اجرت دی کوئی چالو یا پڑھی اطلاع نئیں۔"],
  "Mark read": ["پڑھا ہوا نشان لگائیں", "پڑھیا ہویا نشان لاؤ"],
  "Dismiss alert": ["اطلاع ہٹائیں", "اطلاع ہٹاؤ"],
  "Related records": ["متعلقہ ریکارڈ", "نال دے ریکارڈ"],
  "Record type": ["ریکارڈ کی قسم", "ریکارڈ دی قسم"],
  "Payment": ["ادائیگی", "ادائیگی"],
  "Work day": ["کام کا دن", "کم دا دن"],
  "Advance": ["پیشگی رقم", "پیشگی رقم"],
  "Deduction": ["کٹوتی", "کٹوتی"],
  "Overtime": ["اوور ٹائم", "اوور ٹائم"],
  "Holiday": ["چھٹی", "چھٹی"],
  "Absence": ["غیر حاضری", "غیر حاضری"],
  "Note": ["نوٹ", "نوٹ"],
  "Work date": ["کام کی تاریخ", "کم دی تاریخ"],
  "Payment date": ["ادائیگی کی تاریخ", "ادائیگی دی تاریخ"],
  "Amount (PKR)": ["رقم (پاکستانی روپے)", "رقم (پاکستانی روپے)"],
  "Cash received (PKR)": ["اصل وصولی (پاکستانی روپے)", "اصل وصولی (پاکستانی روپے)"],
  "Payment type": ["ادائیگی کی قسم", "ادائیگی دی قسم"],
  "Payment method": ["ادائیگی کا طریقہ", "ادائیگی دا طریقہ"],
  "Wage": ["اجرت", "اجرت"],
  "Salary": ["تنخواہ", "تنخواہ"],
  "Partial payment": ["جزوی ادائیگی", "تھوڑی ادائیگی"],
  "Bonus": ["بونس", "بونس"],
  "Cash": ["نقد", "نقد"],
  "Bank": ["بینک", "بینک"],
  "Other": ["دیگر", "ہور"],
  "Coverage start": ["اجرت کی مدت کا آغاز", "اجرت دی مدت دا شروع"],
  "Coverage end": ["اجرت کی مدت کا اختتام", "اجرت دی مدت دا اخیر"],
  "Deduction reason": ["کٹوتی کی وجہ", "کٹوتی دی وجہ"],
  "Authorized deduction": ["منظور شدہ کٹوتی", "منظور ہوئی کٹوتی"],
  "This is a separate receipt": ["یہ ایک الگ رسید ہے", "ایہ وکھری رسید اے"],
  "Delete Record": ["ریکارڈ حذف کریں", "ریکارڈ مٹاؤ"],
  "Confirm record deletion": ["ریکارڈ حذف کرنے کی تصدیق کریں", "ریکارڈ مٹاؤن دی تصدیق کرو"],
  "This record has been deleted.": ["یہ ریکارڈ حذف ہو چکا ہے۔", "ایہ ریکارڈ مٹایا جا چکیا اے۔"],
  "Deleting this record will update your ledger.": ["اس ریکارڈ کو حذف کرنے سے اجرت کا حساب بدل جائے گا۔", "ایہ ریکارڈ مٹاؤن نال اجرت دا حساب بدلے گا۔"],
  "Review Record": ["ریکارڈ دیکھیں", "ریکارڈ ویکھو"],
  "Confirm Record": ["ریکارڈ کی تصدیق کریں", "ریکارڈ دی تصدیق کرو"],
  "Review these details before saving.": ["محفوظ کرنے سے پہلے تفصیل دیکھیں۔", "محفوظ کرن توں پہلاں تفصیل ویکھو۔"],
  "Linked receipt": ["منسلک رسید", "جڑی رسید"],
  "Employment": ["ملازمت", "نوکری"],
  "Primary employment": ["بنیادی ملازمت", "مکھی نوکری"],
  "No jobs saved.": ["کوئی ملازمت محفوظ نہیں۔", "کوئی نوکری محفوظ نئیں۔"],
  "Job": ["ملازمت", "نوکری"],
  "Add job": ["ملازمت شامل کریں", "نوکری پاؤ"],
  "Edit job": ["ملازمت بدلیں", "نوکری بدلو"],
  "Employer": ["آجر", "مالک"],
  "Occupation": ["پیشہ", "کم"],
  "District": ["ضلع", "ضلع"],
  "Province": ["صوبہ", "صوبہ"],
  "Start date": ["آغاز کی تاریخ", "شروع دی تاریخ"],
  "End date": ["اختتامی تاریخ", "اخیر دی تاریخ"],
  "Wage period": ["اجرت کی مدت", "اجرت دی مدت"],
  "Payment schedule": ["ادائیگی کا شیڈول", "ادائیگی دا ویلا"],
  "Employment type": ["ملازمت کی قسم", "نوکری دی قسم"],
  "Daily wage": ["یومیہ اجرت", "دیہاڑی"],
  "Weekly wage": ["ہفتہ وار اجرت", "ہفتے دی اجرت"],
  "Monthly salary": ["ماہانہ تنخواہ", "مہینے دی تنخواہ"],
  "Contract work": ["معاہدے کا کام", "معاہدے دا کم"],
  "Domestic work": ["گھریلو کام", "گھر دا کم"],
  "Daily": ["روزانہ", "روز"],
  "Hourly": ["فی گھنٹہ", "گھنٹے دی"],
  "Weekly": ["ہفتہ وار", "ہفتے دی"],
  "Fortnightly": ["ہر دو ہفتے", "ہر دو ہفتیاں دی"],
  "Monthly": ["ماہانہ", "مہینے دی"],
  "Piece rate": ["فی کام اجرت", "فی کم اجرت"],
  "Wage agreements": ["اجرت کے معاہدے", "اجرت دے معاہدے"],
  "No wage agreements saved.": ["اجرت کا کوئی معاہدہ محفوظ نہیں۔", "اجرت دا کوئی معاہدہ محفوظ نئیں۔"],
  "Add wage agreement": ["اجرت کا معاہدہ شامل کریں", "اجرت دا معاہدہ پاؤ"],
  "Effective from": ["نافذ از", "لاگو توں"],
  "Effective until": ["اس تاریخ تک", "ایس تاریخ تیکر"],
  "Standard hours per day": ["معمول کے یومیہ گھنٹے", "روز دے عام گھنٹے"],
  "Working days per month": ["ماہانہ کام کے دن", "مہینے دے کم والے دن"],
  "Working days per week": ["ہفتہ وار کام کے دن", "ہفتے دے کم والے دن"],
  "Overtime multiplier": ["اوور ٹائم کی شرح کا ضرب", "اوور ٹائم دی شرح دا گنا"],
  "Report type": ["رپورٹ کی قسم", "رپورٹ دی قسم"],
  "Daily statement": ["روزانہ اجرت کی رپورٹ", "روز دی اجرت دی رپورٹ"],
  "Weekly wages": ["ہفتہ وار اجرت", "ہفتے دی اجرت"],
  "Include my name": ["میرا نام شامل کریں", "میرا ناں پاؤ"],
  "Generate report": ["رپورٹ بنائیں", "رپورٹ بناؤ"],
  "Saved reports": ["محفوظ رپورٹس", "محفوظ رپورٹاں"],
  "No saved reports.": ["کوئی رپورٹ محفوظ نہیں۔", "کوئی رپورٹ محفوظ نئیں۔"],
  "Download": ["ڈاؤن لوڈ کریں", "ڈاؤن لوڈ کرو"],
  "Select receipt": ["رسید منتخب کریں", "رسید چنو"],
  "Preview receipt": ["رسید دیکھیں", "رسید ویکھو"],
  "Upload selected receipt": ["منتخب رسید اپ لوڈ کریں", "چنی رسید اپ لوڈ کرو"],
  "Receipt uploaded.": ["رسید اپ لوڈ ہو گئی۔", "رسید اپ لوڈ ہو گئی اے۔"],
  "Saved receipts": ["محفوظ رسیدیں", "محفوظ رسیداں"],
  "No saved receipts.": ["کوئی رسید محفوظ نہیں۔", "کوئی رسید محفوظ نئیں۔"],
  "Receipt": ["رسید", "رسید"],
  "Read payment details": ["ادائیگی کی تفصیل پڑھیں", "ادائیگی دی تفصیل پڑھو"],
  "Review extracted payment": ["رسید سے پڑھی گئی ادائیگی دیکھیں", "رسید توں پڑھی ادائیگی ویکھو"],
  "Check each extracted value before recording it.": ["درج کرنے سے پہلے پڑھی گئی ہر تفصیل جانچیں۔", "لکھن توں پہلاں پڑھی ہر تفصیل ویکھو۔"],
  "Extraction confidence": ["پڑھنے پر اعتماد", "پڑھن اُتے بھروسا"],
  "High": ["زیادہ", "ودھ"],
  "Medium": ["درمیانہ", "درمیانا"],
  "Low": ["کم", "گھٹ"],
  "Use in payment draft": ["ادائیگی کے مسودے میں استعمال کریں", "ادائیگی دے مسودے وچ ورتو"],
  "Choose a JPEG, PNG, WebP or PDF file up to 10 MB.": ["10 ایم بی تک کی JPEG، PNG، WebP یا PDF فائل منتخب کریں۔", "10 ایم بی تیکر دی JPEG، PNG، WebP یا PDF فائل چنو۔"],
  "Your Employment Rights": ["ملازمت میں آپ کے حقوق", "نوکری وچ تہاڈے حق"],
  "Understand rights related to your work.": ["اپنے کام سے متعلق حقوق جانیں۔", "اپنے کم نال جڑے حق جانو۔"],
  "Minimum Wage": ["کم از کم اجرت", "گھٹ توں گھٹ اجرت"],
  "Check official wage notifications for your location.": ["اپنے علاقے کی اجرت کے سرکاری نوٹیفکیشن دیکھیں۔", "اپنے علاقے دی مزدوری دے سرکاری نوٹس ویکھو۔"],
  "Working Hours & Overtime": ["کام کے اوقات اور اوور ٹائم", "کم دے ویلے تے اوور ٹائم"],
  "Know working hours and overtime rules.": ["کام کے اوقات اور اوور ٹائم کے اصول جانیں۔", "کم دے ویلے تے اوور ٹائم دے اصول جانو۔"],
  "Workplace Safety": ["کام کی جگہ پر حفاظت", "کم دی تھاں دی حفاظت"],
  "Guidance for a safe and healthy workplace.": ["محفوظ اور صحت مند کام کی جگہ کے لیے رہنمائی۔", "محفوظ تے صحت مند کم والی تھاں لئی رہنمائی۔"],
  "Your question": ["آپ کا سوال", "تہاڈا سوال"],
  "Ask about rights": ["حقوق کے بارے میں پوچھیں", "حقاں بارے پچھو"],
  "Verified provision": ["تصدیق شدہ قانونی شق", "تصدیق ہوئی قانونی شق"],
  "Reported terms": ["بتائی گئی شرائط", "دسیاں ہوئیاں شرطاں"],
  "Potential concern": ["ممکنہ مسئلہ", "ممکن مسئلہ"],
  "Possible duplicate receipts": ["ممکنہ دہرائی گئی رسیدیں", "شاید دہرائیاں ہوئیاں رسیداں"],
  "Overtime exceeds total hours": ["اوور ٹائم کل گھنٹوں سے زیادہ ہے", "اوور ٹائم سارے گھنٹیاں توں ودھ اے"],
  "Missing information": ["نامکمل معلومات", "گھٹ معلومات"],
  "General guidance": ["عمومی رہنمائی", "عام رہنمائی"],
  "Urgent safety guidance": ["فوری حفاظتی رہنمائی", "فوری حفاظت دی رہنمائی"],
  "Official sources": ["سرکاری ذرائع", "سرکاری ذریعے"],
  "Official source": ["سرکاری ذریعہ", "سرکاری ذریعہ"],
  "Verification": ["تصدیق", "تصدیق"],
  "Verified": ["تصدیق شدہ", "تصدیق ہویا"],
  "Unverified": ["تصدیق باقی ہے", "تصدیق باقی اے"],
  "Superseded": ["متبادل جاری ہو چکا ہے", "بدل جاری ہو چکیا اے"],
  "Withdrawn": ["واپس لیا گیا", "واپس لیا گیا"],
  "Include unverified sources": ["غیر تصدیق شدہ ذرائع بھی دکھائیں", "غیر تصدیق ذریعے وی وکھاؤ"],
  "No sources found.": ["کوئی ذریعہ نہیں ملا۔", "کوئی ذریعہ نئیں لبھیا۔"],
  "No verified minimum wage was found for this date and jurisdiction.": ["اس تاریخ اور علاقے کے لیے تصدیق شدہ کم از کم اجرت نہیں ملی۔", "ایس تاریخ تے علاقے لئی تصدیق ہوئی گھٹ توں گھٹ اجرت نئیں لبھی۔"],
  "Jurisdiction": ["قانونی علاقہ", "قانونی علاقہ"],
  "All jurisdictions": ["تمام علاقے", "سارے علاقے"],
  "Last verified": ["آخری تصدیق", "اخیرلی تصدیق"],
  "Section": ["شق", "شق"],
  "Federal": ["وفاقی", "وفاقی"],
  "Punjab": ["پنجاب", "پنجاب"],
  "Sindh": ["سندھ", "سندھ"],
  "Khyber Pakhtunkhwa": ["خیبر پختونخوا", "خیبر پختونخوا"],
  "Balochistan": ["بلوچستان", "بلوچستان"],
  "Islamabad": ["اسلام آباد", "اسلام آباد"],
  "Gilgit-Baltistan": ["گلگت بلتستان", "گلگت بلتستان"],
  "Azad Kashmir": ["آزاد کشمیر", "آزاد کشمیر"],
  "Date (YYYY-MM-DD)": ["تاریخ (YYYY-MM-DD)", "تاریخ (YYYY-MM-DD)"],
  "Check verified rate": ["تصدیق شدہ شرح دیکھیں", "تصدیق ہوئی شرح ویکھو"],
  "Rights assessment": ["حقوق کا جائزہ", "حقاں دا جائزہ"],
  "Preview assessment": ["جائزہ دیکھیں", "جائزہ ویکھو"],
  "Save assessment": ["جائزہ محفوظ کریں", "جائزہ محفوظ کرو"],
  "The assessment save could not be verified.": ["جائزہ محفوظ ہونے کی تصدیق نہیں ہو سکی۔", "جائزہ محفوظ ہون دی تصدیق نئیں ہوئی۔"],
  "Assessment saved.": ["جائزہ محفوظ ہو گیا۔", "جائزہ محفوظ ہو گیا اے۔"],
  "No concerns reported for this period.": ["اس مدت کے لیے کوئی مسئلہ رپورٹ نہیں ہوا۔", "ایس مدت لئی کوئی مسئلہ رپورٹ نئیں ہویا۔"],
  "Contractual concern": ["معاہدے سے متعلق مسئلہ", "معاہدے نال جڑیا مسئلہ"],
  "Potential legal concern": ["ممکنہ قانونی مسئلہ", "ممکن قانونی مسئلہ"],
  "Record gap": ["ریکارڈ میں کمی", "ریکارڈ وچ گھاٹا"],
  "Protection resources": ["تحفظ کے وسائل", "حفاظت دے وسیلے"],
  "No verified resources found.": ["کوئی تصدیق شدہ وسیلہ نہیں ملا۔", "کوئی تصدیق ہویا وسیلہ نئیں لبھیا۔"],
  "Protection assessment": ["تحفظ کا جائزہ", "حفاظت دا جائزہ"],
  "Unpaid wages": ["بقایا اجرت", "رہندی اجرت"],
  "Unfair deductions": ["غیر منصفانہ کٹوتیاں", "بے انصافی دیاں کٹوتیاں"],
  "Unsafe conditions": ["غیر محفوظ حالات", "خطرے والے حالات"],
  "Harassment": ["ہراسانی", "ہراسانی"],
  "Threats": ["دھمکیاں", "دھمکیاں"],
  "Forced labour": ["جبری مشقت", "جبری مشقت"],
  "Issue": ["مسئلہ", "مسئلہ"],
  "Immediate danger": ["فوری خطرہ", "فوری خطرہ"],
  "Documents withheld": ["دستاویزات روک لی گئی ہیں", "کاغذ روک لیے گئے نیں"],
  "Movement restricted": ["نقل و حرکت پر پابندی", "آؤن جان اُتے پابندی"],
  "Debt to employer": ["آجر کا قرض", "مالک دا قرض"],
  "Debt used to compel work": ["قرض کے ذریعے کام پر مجبور کیا گیا", "قرض نال کم کرن لئی مجبور کیتا گیا"],
  "Check protection options": ["تحفظ کے طریقے دیکھیں", "حفاظت دے طریقے ویکھو"],
  "Contact Helpline": ["ہیلپ لائن سے رابطہ کریں", "ہیلپ لائن نال رابطہ کرو"],
  "Call": ["فون کریں", "فون کرو"],
  "Call police": ["پولیس کو فون کریں", "پولیس نوں فون کرو"],
  "Call rescue": ["ریسکیو کو فون کریں", "ریسکیو نوں فون کرو"],
  "Create Employment Contract": ["ملازمت کا معاہدہ بنائیں", "نوکری دا معاہدہ بناؤ"],
  "Contract draft": ["معاہدے کا مسودہ", "معاہدے دا مسودہ"],
  "Download Contract": ["معاہدہ ڈاؤن لوڈ کریں", "معاہدہ ڈاؤن لوڈ کرو"],
  "Saved contracts": ["محفوظ معاہدے", "محفوظ معاہدے"],
  "Save PDF to evidence vault": ["پی ڈی ایف ثبوتوں میں محفوظ کریں", "پی ڈی ایف ثبوتاں وچ محفوظ کرو"],
  "No saved contracts.": ["کوئی معاہدہ محفوظ نہیں۔", "کوئی معاہدہ محفوظ نئیں۔"],
  "Edit contract": ["معاہدہ بدلیں", "معاہدہ بدلو"],
  "Contract explanation": ["معاہدے کی وضاحت", "معاہدے دی سمجھ"],
  "Unsigned draft": ["غیر دستخط شدہ مسودہ", "بغیر دستخطاں دا مسودہ"],
  "Document language": ["دستاویز کی زبان", "کاغذ دی بولی"],
  "Contract documents are available in Urdu and English. Punjabi explanations are available.": ["معاہدے کی دستاویز اردو اور انگریزی میں ہے۔ پنجابی وضاحت دستیاب ہے۔", "معاہدے دا کاغذ اردو تے انگریزی وچ اے۔ پنجابی سمجھ دستیاب اے۔"],
  "Worker name": ["مزدور کا نام", "مزدور دا ناں"],
  "Job title": ["کام کا عنوان", "کم دا ناں"],
  "Work location": ["کام کی جگہ", "کم دی تھاں"],
  "Days per week": ["ہفتے میں کام کے دن", "ہفتے دے کم والے دن"],
  "Duties": ["ذمہ داریاں", "ذمے واریاں"],
  "Leave terms": ["چھٹی کی شرائط", "چھٹی دیاں شرطاں"],
  "Additional terms": ["مزید شرائط", "ہور شرطاں"],
  "Employer address": ["آجر کا پتہ", "مالک دا پتا"],
  "Version": ["ورژن", "ورژن"],
  "Personal & Employment Information": ["ذاتی اور ملازمت کی معلومات", "ذاتی تے نوکری دی معلومات"],
  "Your profile, job details and work information.": ["آپ کا پروفائل، ملازمت اور کام کی تفصیل۔", "تہاڈا پروفائل تے کم دی تفصیل۔"],
  "Edit Profile": ["پروفائل بدلیں", "پروفائل بدلو"],
  "No profile saved.": ["کوئی پروفائل محفوظ نہیں۔", "کوئی پروفائل محفوظ نئیں۔"],
  "Display name": ["ظاہر ہونے والا نام", "وکھاؤن والا ناں"],
  "Language Preferences": ["زبان کی ترتیبات", "بولی دیاں ترتیباں"],
  "Choose Urdu, English or Punjabi.": ["اردو، انگریزی یا پنجابی منتخب کریں۔", "اردو، انگریزی یا پنجابی چنو۔"],
  "Language": ["زبان", "بولی"],
  "Urdu": ["اردو", "اردو"],
  "English": ["انگریزی", "انگریزی"],
  "Punjabi": ["پنجابی", "پنجابی"],
  "Assistant Voice Settings": ["معاون کی آواز کی ترتیبات", "مددگار دی آواز دیاں ترتیباں"],
  "Choose the assistant’s voice and playback.": ["معاون کی آواز اور سننے کی ترتیبات منتخب کریں۔", "مددگار دی آواز تے سنن دیاں ترتیباں چنو۔"],
  "Assistant voice": ["معاون کی آواز", "معاون دی آواز"],
  "Female": ["خاتون کی آواز", "زنانی آواز"],
  "Male": ["مرد کی آواز", "مردانی آواز"],
  "Speaking rate": ["آواز کی رفتار", "بولن دی چال"],
  "Autoplay": ["خودکار آواز", "آپے چلدی آواز"],
  "Voice-first controls": ["آواز کو ترجیح دیں", "آواز نوں پہل دیو"],
  "Listening timeout (seconds)": ["سننے کی مدت (سیکنڈ)", "سنن دا ویلا (سیکنڈ)"],
  "Automatic Spoken Greetings": ["خودکار صوتی سلام", "آپے بولیا سلام"],
  "Hear a greeting when you return Home.": ["ہوم پر واپسی پر سلام سنیں۔", "ہوم ول پرت کے سلام سنو۔"],
  "Spoken greeting consent": ["صوتی سلام کی رضامندی", "بولے سلام دی منظوری"],
  "Greeting frequency": ["سلام کی تکرار", "سلام دی واری"],
  "Every open": ["ہر بار کھولنے پر", "ہر وار کھولن تے"],
  "Once per day": ["روز ایک بار", "روز اک وار"],
  "Off": ["بند", "بند"],
  "On": ["آن", "چالو"],
  "Accessibility Settings": ["رسائی کی ترتیبات", "رسائی دیاں ترتیباں"],
  "Choose text size and accessibility mode.": ["متن کا سائز اور رسائی کا طریقہ منتخب کریں۔", "لکھت دا سائز تے رسائی دا طریقہ چنو۔"],
  "Text size": ["متن کا سائز", "لکھت دا سائز"],
  "Normal": ["عام", "عام"],
  "Large": ["بڑا", "وڈا"],
  "Extra large": ["بہت بڑا", "بہت وڈا"],
  "Accessibility mode": ["رسائی کا طریقہ", "رسائی دا طریقہ"],
  "Standard": ["معمول", "عام"],
  "Simple reading": ["آسان مطالعہ", "سوکھا پڑھنا"],
  "Screen reader": ["اسکرین ریڈر", "اسکرین ریڈر"],
  "Privacy & Quiet Mode": ["رازداری اور خاموش موڈ", "رازداری تے چپ موڈ"],
  "Manage saved-data consents and quiet mode.": ["ڈیٹا محفوظ کرنے کی رضامندی اور خاموش موڈ بدلیں۔", "ڈیٹا محفوظ کرن دی منظوری تے چپ موڈ بدلو۔"],
  "Quiet mode": ["خاموش موڈ", "چپ موڈ"],
  "Allow storage of profile details": ["پروفائل کی معلومات محفوظ کرنے کی اجازت", "پروفائل دی معلومات محفوظ کرن دی اجازت"],
  "Allow storage of employment details": ["ملازمت کی معلومات محفوظ کرنے کی اجازت", "نوکری دی معلومات محفوظ کرن دی اجازت"],
  "Allow storage of wage records and receipts": ["اجرت کے ریکارڈ اور رسیدیں محفوظ کرنے کی اجازت", "اجرت دا ریکارڈ تے رسیداں محفوظ کرن دی اجازت"],
  "Allow storage of conversation history": ["گفتگو کی تاریخ محفوظ کرنے کی اجازت", "گلاں دا ریکارڈ محفوظ کرن دی اجازت"],
  "Save consent choices": ["رضامندی کے انتخاب محفوظ کریں", "منظوری دیاں چوناں محفوظ کرو"],
  "Save quiet mode": ["خاموش موڈ محفوظ کریں", "چپ موڈ محفوظ کرو"],
  "Replay App Tour": ["ایپ کا تعارف دوبارہ دیکھیں", "ایپ دا تعارف فیر ویکھو"],
  "Start tour": ["تعارف شروع کریں", "تعارف شروع کرو"],
  "Previous": ["پچھلا", "پچھلا"],
  "Next": ["اگلا", "اگلا"],
  "Finish tour": ["تعارف مکمل کریں", "تعارف پورا کرو"],
  "Skip tour": ["تعارف چھوڑیں", "تعارف چھڈو"],
  "Export My Data": ["میرا ڈیٹا برآمد کریں", "میرا ڈیٹا کڈھو"],
  "Download JSON": ["JSON ڈاؤن لوڈ کریں", "JSON ڈاؤن لوڈ کرو"],
  "Download ZIP with files": ["فائلوں سمیت ZIP ڈاؤن لوڈ کریں", "فائلاں سمیت ZIP ڈاؤن لوڈ کرو"],
  "Delete My Data": ["میرا ڈیٹا حذف کریں", "میرا ڈیٹا مٹاؤ"],
  "This permanently deletes your saved account data and files.": ["اس سے آپ کے اکاؤنٹ کا محفوظ ڈیٹا اور فائلیں مستقل حذف ہو جائیں گی۔", "ایہدے نال تہاڈے اکاؤنٹ دا محفوظ ڈیٹا تے فائلاں پکا مٹ جان گیاں۔"],
  "Type DELETE MY ACCOUNT to confirm.": ["تصدیق کے لیے DELETE MY ACCOUNT لکھیں۔", "تصدیق لئی DELETE MY ACCOUNT لکھو۔"],
  "Confirmation phrase": ["تصدیقی عبارت", "تصدیق دے لفظ"],
  "Delete account permanently": ["اکاؤنٹ مستقل حذف کریں", "اکاؤنٹ پکا مٹاؤ"],
  "Account and data deleted.": ["اکاؤنٹ اور ڈیٹا حذف ہو گئے۔", "اکاؤنٹ تے ڈیٹا مٹ گئے نیں۔"],
  "Saved data deleted. The sign-in account may remain.": ["محفوظ ڈیٹا حذف ہو گیا۔ لاگ اِن اکاؤنٹ باقی ہو سکتا ہے۔", "محفوظ ڈیٹا مٹ گیا اے۔ لاگ اِن اکاؤنٹ رہ سکدا اے۔"],
  "Deletion could not be verified. Some saved data may already be gone.": ["حذف ہونے کی تصدیق نہیں ہو سکی۔ کچھ ڈیٹا پہلے ہی حذف ہو سکتا ہے۔", "مٹاؤن دی تصدیق نئیں ہوئی۔ کجھ ڈیٹا پہلاں ای مٹیا ہو سکدا اے۔"],
  "Log Out": ["لاگ آؤٹ کریں", "لاگ آؤٹ کرو"],
  "Sign out everywhere": ["تمام آلات سے لاگ آؤٹ کریں", "سارے آلےآں توں لاگ آؤٹ کرو"],
  "Loading…": ["لوڈ ہو رہا ہے…", "لوڈ ہو ریا اے…"],
  "Working…": ["کارروائی جاری ہے…", "کم ہو ریا اے…"],
  "Unavailable. Please try again.": ["دستیاب نہیں۔ دوبارہ کوشش کریں۔", "دستیاب نئیں۔ فیر کوشش کرو۔"],
  "Connection interrupted. Try again.": ["رابطہ ٹوٹ گیا۔ دوبارہ کوشش کریں۔", "رابطہ ٹٹ گیا۔ فیر کوشش کرو۔"],
  "Sign in to continue.": ["آگے بڑھنے کے لیے لاگ اِن کریں۔", "اگے ودھن لئی لاگ اِن کرو۔"],
  "Allow the required consent in Privacy & Quiet Mode.": ["رازداری اور خاموش موڈ میں متعلقہ اجازت دیں۔", "رازداری تے چپ موڈ وچ لوڑ والی اجازت دیو۔"],
  "The server copy changed. Reload it and review before saving.": ["سرور پر ریکارڈ بدل گیا ہے۔ محفوظ کرنے سے پہلے دوبارہ دیکھیں۔", "سرور اُتے ریکارڈ بدل گیا اے۔ محفوظ کرن توں پہلاں فیر ویکھو۔"],
  "Check the values and try again.": ["تفصیل دیکھ کر دوبارہ کوشش کریں۔", "تفصیل ویکھ کے فیر کوشش کرو۔"],
  "Too many requests. Try again later.": ["بہت زیادہ درخواستیں ہیں۔ کچھ دیر بعد کوشش کریں۔", "بہت ساریاں درخواستاں نیں۔ تھوڑی دیر بعد کوشش کرو۔"],
  "Check the saved list before starting another draft.": ["نیا مسودہ شروع کرنے سے پہلے محفوظ فہرست دیکھیں۔", "نواں مسودہ شروع کرن توں پہلاں محفوظ فہرست ویکھو۔"],
  "Contact could not be opened.": ["رابطہ نہیں کھل سکا۔", "رابطہ کھل نئیں سکیا۔"],
  "Retry": ["دوبارہ کوشش کریں", "فیر کوشش کرو"],
  "Reload latest": ["تازہ ریکارڈ لائیں", "تازہ ریکارڈ لیاؤ"],
  "Load more": ["مزید دیکھیں", "ہور ویکھو"],
  "None selected": ["کوئی انتخاب نہیں", "کوئی چنیا نئیں"],
  "Close": ["بند کریں", "بند کرو"],
  "Close dialog": ["یہ خانہ بند کریں", "ایہ خانہ بند کرو"],
  "Cancel": ["منسوخ کریں", "رد کرو"],
  "Review": ["جائزہ لیں", "ویکھ لو"],
  "Confirm": ["تصدیق کریں", "تصدیق کرو"],
  "Saved.": ["محفوظ ہو گیا۔", "محفوظ ہو گیا اے۔"],
  "Yes": ["ہاں", "ہاں"],
  "No": ["نہیں", "نئیں"],
  "PKR": ["روپے", "روپے"],
};

export function useMoneyCopy() {
  const { locale: language } = useLocale();
  const rtl = language !== "en";
  const t = (text: string) => language === "en" ? text : moneyCopy[text]?.[language === "ur" ? 0 : 1] ?? translate(text, language);
  return { language, rtl, t };
}

export function pakistanToday() {
  const date = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Karachi", year: "numeric", month: "2-digit", day: "2-digit" });
  const parts = Object.fromEntries(date.formatToParts().map(({ type, value }) => [type, value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}

export function monthPeriod(month: string, job?: string): api.Period {
  const [year, index] = month.split("-").map(Number);
  const end = `${month}-${String(new Date(Date.UTC(year!, index!, 0)).getUTCDate()).padStart(2, "0")}`;
  const today = pakistanToday();
  return { start: `${month}-01`, end: end < today ? end : today, employment_id: job };
}

export function pkr(value: string | null | undefined, language: Locale) {
  const decimals = Math.min(value?.split(".")[1]?.length ?? 0, 2);
  const formatted = formatNumber(value, language, decimals);
  return formatted === "—" ? formatted : `${isolateNumber(formatted)} ${translate("PKR", language)}`;
}

type ReadState<T> = { key: string; data?: T; error?: unknown };
export function useMoneyRead<T>(key: string, load: (signal: AbortSignal) => Promise<T>, enabled = true, observe = false) {
  const [state, setState] = useState<ReadState<T>>();
  const [revision, setRevision] = useState(0);
  const reload = () => setRevision((value) => value + 1);
  const identity = `${key}:${revision}`;
  useEffect(() => {
    if (!observe) return;
    return api.subscribeMoneyRefresh(reload);
  }, [observe]);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    load(controller.signal).then(
      (data) => { if (!controller.signal.aborted) setState({ key: identity, data }); },
      (error: unknown) => { if (!controller.signal.aborted) setState({ key: identity, error }); },
    );
    return () => controller.abort();
  }, [identity, enabled]);
  const current = state?.key === identity && enabled ? state : undefined;
  return { data: current?.data, error: current?.error, loading: enabled && !current, reload };
}

type Query<T> = ReturnType<typeof useMoneyRead<T>>;
function failureKey(error: unknown) {
  if (error instanceof ApiError) {
    if (error.code === "CONSENT_REQUIRED") return "Allow the required consent in Privacy & Quiet Mode.";
    if (error.status === 401) return "Sign in to continue.";
    if (error.status === 409) return "The server copy changed. Reload it and review before saving.";
    if (error.status === 429) return "Too many requests. Try again later.";
    if (error.status === 0) return "Connection interrupted. Try again.";
    if ([413, 415, 422].includes(error.status)) return "Check the values and try again.";
  }
  return error instanceof Error && error.message === "FILE_UNSUPPORTED"
    ? "Choose a JPEG, PNG, WebP or PDF file up to 10 MB."
    : "Unavailable. Please try again.";
}

export function MoneyText({ children, translateContent = true, ...props }: React.ComponentProps<typeof Label>) {
  const { t, rtl } = useMoneyCopy();
  return <Label {...props} translateContent={false}
    style={[rtl && { writingDirection: "rtl", textAlign: "right" }, props.style]}>
    {translateContent && typeof children === "string" ? t(children) : children}
  </Label>;
}

export function MoneyRead<T>({ state, children }: { state: Query<T>; children: (data: T) => React.ReactNode }) {
  if (state.loading) return <View style={q.moneyInline} accessibilityLiveRegion="polite"><ActivityIndicator color="#03632c" /><MoneyText>Loading…</MoneyText></View>;
  if (state.error) return <><MoneyText accessibilityRole="alert" style={q.error}>{failureKey(state.error)}</MoneyText><MoneyButton label="Retry" onPress={state.reload} /></>;
  return state.data === undefined ? null : <>{children(state.data)}</>;
}

export function MoneyButton({ label, onPress, disabled, selected, light, danger }: {
  label: string; onPress: () => void; disabled?: boolean; selected?: boolean; light?: boolean; danger?: boolean;
}) {
  const { t } = useMoneyCopy();
  return <Pressable accessibilityRole="button" accessibilityLabel={t(label)}
    accessibilityState={{ disabled, selected }} disabled={disabled} onPress={onPress}
    style={[q.button, light && { backgroundColor: "#e8f3df" }, selected && { backgroundColor: "#03632c" }, danger && { backgroundColor: "#a42320" }, disabled && { opacity: 0.48 }]}>
    <MoneyText style={[q.buttonText, light && !selected && { color: "#06351d" }]}>{label}</MoneyText>
  </Pressable>;
}

function Field({ label, value, onChange, ltr, multiline, maxLength = 120 }: {
  label: string; value: string; onChange: (value: string) => void; ltr?: boolean; multiline?: boolean; maxLength?: number;
}) {
  const { t, rtl } = useMoneyCopy();
  return <View style={q.group}>
    <MoneyText style={q.inputLabel}>{label}</MoneyText>
    <TextInput accessibilityLabel={t(label)} value={value} onChangeText={onChange} maxLength={maxLength}
      multiline={multiline} autoCapitalize="none" autoCorrect={false}
      style={[q.input, { textAlign: ltr || !rtl ? "left" : "right", writingDirection: ltr || !rtl ? "ltr" : "rtl" },
        !ltr && rtl && { fontFamily: arabicFont() }, multiline && { minHeight: 72, textAlignVertical: "top" }]} />
  </View>;
}

type Choice<T extends string> = readonly [value: T, label: string];
function Choices<T extends string>({ label, options, value, onChange }: {
  label: string; options: readonly Choice<T>[]; value: T; onChange: (value: T) => void;
}) {
  const { rtl } = useMoneyCopy();
  return <View style={q.group}>
    <MoneyText style={q.inputLabel}>{label}</MoneyText>
    <View style={[q.moneyInline, rtl && { flexDirection: "row-reverse" }]}>
      {options.map(([key, text]) => <MoneyButton key={key} label={text} light selected={key === value} onPress={() => onChange(key)} />)}
    </View>
  </View>;
}

function Toggle({ label, value, onChange }: { label: string; value: boolean; onChange: (value: boolean) => void }) {
  const { t, rtl } = useMoneyCopy();
  return <View style={[q.switchRow, rtl && { flexDirection: "row-reverse" }, { gap: 10 }]}>
    <MoneyText style={{ flex: 1 }}>{label}</MoneyText>
    <Switch accessibilityLabel={t(label)} value={value} onValueChange={onChange} trackColor={{ true: "#037338", false: "#a5afa5" }} />
  </View>;
}

function useMoneyTask() {
  const active = useRef<AbortController | null>(null);
  const retry = useRef<(() => void) | null>(null);
  const [state, setState] = useState({ busy: false, error: "", conflict: false });
  useEffect(() => () => { active.current?.abort(); active.current = null; }, []);
  function clear() {
    if (active.current) return;
    retry.current = null;
    setState({ busy: false, error: "", conflict: false });
  }
  function fail(error: string) {
    retry.current = null;
    setState({ busy: false, error, conflict: false });
  }
  function cancel() {
    active.current?.abort();
    active.current = null;
    setState({ busy: false, error: "", conflict: false });
  }
  async function run(work: (signal: AbortSignal) => Promise<void>, options: { retry?: boolean; ambiguous?: string; failure?: string } = {}) {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    retry.current = options.retry === false ? null : () => { void run(work, options); };
    setState({ busy: true, error: "", conflict: false });
    try {
      await work(controller.signal);
      if (active.current === controller) {
        retry.current = null;
        setState({ busy: false, error: "", conflict: false });
      }
    } catch (error) {
      if (active.current !== controller) return;
      const conflict = error instanceof ApiError && error.status === 409 && error.code !== "IDEMPOTENCY_CONFLICT";
      const ambiguous = !(error instanceof ApiError) || error.status === 0 || error.status >= 500;
      if (conflict || (error instanceof ApiError && !error.retryable && !ambiguous && error.status !== 429)) retry.current = null;
      setState({ busy: false, error: options.ambiguous && ambiguous ? options.ambiguous : options.failure ?? failureKey(error), conflict });
    } finally {
      if (active.current === controller) active.current = null;
    }
  }
  return { ...state, clear, fail, cancel, run, canRetry: !!retry.current, retry: () => retry.current?.() };
}
type Task = ReturnType<typeof useMoneyTask>;

function TaskState({ task, reload, cancel }: { task: Task; reload?: () => void; cancel?: boolean }) {
  if (task.busy) return <>
    <View style={q.moneyInline} accessibilityLiveRegion="polite"><ActivityIndicator color="#03632c" /><MoneyText>Working…</MoneyText></View>
    {cancel && <MoneyButton label="Cancel" light onPress={task.cancel} />}
  </>;
  if (!task.error) return null;
  return <>
    <MoneyText accessibilityRole="alert" style={q.error}>{task.error}</MoneyText>
    {task.conflict && reload && <MoneyButton label="Reload latest" light onPress={reload} />}
    {task.canRetry && <MoneyButton label="Retry" light onPress={task.retry} />}
  </>;
}

function useCreateKey() {
  const previous = useRef<{ payload: string; key: string } | undefined>(undefined);
  return (body: unknown) => {
    const payload = JSON.stringify(body);
    if (previous.current?.payload === payload) return previous.current.key;
    const key = newIdempotencyKey();
    previous.current = { payload, key };
    return key;
  };
}

function Details({ values }: { values: readonly (readonly [string, string | number | null | undefined])[] }) {
  return <>{values.filter(([, value]) => value != null && value !== "").map(([label, value]) =>
    <View key={label} style={q.moneyDetail}><MoneyText style={q.inputLabel}>{label}</MoneyText>
      <Label translateContent={false} style={q.body}>{String(value)}</Label></View>)}</>;
}

const recordKinds: Choice<api.RecordKind>[] = [
  ["payment", "Payment"], ["work_day", "Work day"], ["advance", "Advance"], ["deduction", "Deduction"],
  ["overtime", "Overtime"], ["holiday", "Holiday"], ["absence", "Absence"], ["note", "Note"],
];
export const recordKindLabel = (kind: api.RecordKind) => recordKinds.find(([value]) => value === kind)?.[1] ?? "Note";
const paymentTypes = [["wage", "Wage"], ["salary", "Salary"], ["partial", "Partial payment"], ["bonus", "Bonus"]] as const;
const methods = [["cash", "Cash"], ["bank", "Bank"], ["jazzcash", "JazzCash"], ["easypaisa", "Easypaisa"], ["other", "Other"]] as const;
export const arrangements = [["daily", "Daily"], ["hourly", "Hourly"], ["weekly", "Weekly"], ["monthly", "Monthly"], ["piece_rate", "Piece rate"]] as const;
const provinces = [["punjab", "Punjab"], ["sindh", "Sindh"], ["khyber_pakhtunkhwa", "Khyber Pakhtunkhwa"], ["balochistan", "Balochistan"], ["islamabad", "Islamabad"], ["gilgit_baltistan", "Gilgit-Baltistan"], ["azad_kashmir", "Azad Kashmir"]] as const;
const jurisdictions = [["federal", "Federal"], ...provinces] as const;
const jurisdictionLabel = (value: api.Jurisdiction) => jurisdictions.find(([key]) => key === value)?.[1] ?? value;
const languages = [["ur", "Urdu"], ["en", "English"], ["pa", "Punjabi"]] as const;
const optionLabel = <T extends string>(options: readonly Choice<T>[], value?: T | null) => options.find(([key]) => key === value)?.[1];
const decimal = (text: string, min = 0.01, max = 10_000_000, pattern = /^\d+(?:\.\d{1,2})?$/) => {
  const value = normalizeDigits(text.trim());
  return pattern.test(value) && Number(value) >= min && Number(value) <= max ? value : null;
};
const diaryHours = (value: string) => decimal(value, Number.MIN_VALUE, 24, /^\d+(?:\.\d+)?$/);
const dateValue = (text: string) => normalizeDigits(text.trim());
const validPeriod = (start: string, end: string) => validDate(start) && validDate(end) && start <= end && end <= pakistanToday();
export function JobChoices({ jobs, value, onChange }: { jobs: api.Job[]; value: string; onChange: (value: string) => void }) {
  const { language } = useMoneyCopy();
  return <Choices label="Employment" options={[["", "Primary employment"], ...jobs.map((job) =>
    [job.employment_id, occupationLabel(job.occupation ?? "", language) || "Job"] as const)]} value={value} onChange={onChange} />;
}

type MoneySection = "month" | "records" | "record" | "receipts" | "reports" | "alerts" | "alert" | "rights" | "minimum" | "assessment" | "protection" | "sources" | "contracts" | "profile" | "language" | "voices" | "greetings" | "accessibility" | "privacy" | "tour" | "export" | "delete" | "logout";
type MoneyWorkflow = { kind: "money"; section: MoneySection; id?: string; paid?: string; context?: string };
const moneyActions: Record<string, MoneySection> = {
  month: "month", records: "records", addPayment: "record", editRecord: "record", uploadReceipt: "receipts",
  documents: "receipts", downloadWages: "reports", employment: "rights", hours: "assessment", minimum: "minimum",
  safety: "protection", helpline: "protection", contract: "contracts", downloadContract: "contracts",
  profile: "profile", language: "language", voices: "voices", accessibility: "accessibility",
  tour: "tour", export: "export", delete: "delete", logout: "logout",
};
export function moneyAction(action: PageAction, id?: string): MoneyWorkflow | undefined {
  const section = action === "editRecord" && !id ? "records" : moneyActions[action];
  return section ? { kind: "money", section, id, context: action } : undefined;
}

const sectionTitle: Record<MoneySection, string> = {
  month: "Choose month", records: "All Records", record: "Edit Record",
  receipts: "Upload Receipt", reports: "Download Report", alerts: "Wage alerts", alert: "Wage alerts",
  rights: "Your Employment Rights", minimum: "Minimum Wage", assessment: "Rights assessment",
  protection: "Protection resources", sources: "Official sources", contracts: "Contract draft",
  profile: "Personal & Employment Information", language: "Language Preferences",
  voices: "Assistant Voice Settings", greetings: "Automatic Spoken Greetings",
  accessibility: "Accessibility Settings", privacy: "Privacy & Quiet Mode", tour: "Replay App Tour",
  export: "Export My Data", delete: "Delete My Data", logout: "Log Out",
};

export function MoneyPanel({
  panel, onClose, period = monthPeriod(pakistanToday().slice(0, 7)), onMonth,
}: {
  panel: MoneyWorkflow; onClose: () => void; period?: api.Period; onMonth?: (month: string) => void;
}) {
  const [stack, setStack] = useState([panel]);
  const current = stack[stack.length - 1]!;
  const [blocking, setBlocking] = useState(false);
  const open = (section: MoneySection, id?: string, context?: string) => setStack((previous) => [...previous, { kind: "money", section, id, context }]);
  const back = () => {
    if (!blocking) {
      if (stack.length > 1) setStack(stack.slice(0, -1));
      else onClose();
    }
  };
  const { language, rtl, t } = useMoneyCopy();
  let content: React.ReactNode;
  switch (current.section) {
    case "month": content = <MonthForm month={period.start.slice(0, 7)} onSave={(value) => { onMonth?.(value); back(); }} />; break;
    case "records": content = <RecordList period={period} attendance={current.context === "attendance"} open={(id) => open("record", id)} />; break;
    case "record": content = <RecordPanel period={period} id={current.id} paid={current.paid} attendance={current.context === "attendance"} onSaved={back} />; break;
    case "receipts": content = <ReceiptPanel period={period} />; break;
    case "reports": content = <ReportsPanel initialPeriod={period} />; break;
    case "alerts": content = <AlertList open={(id) => open("alert", id)} />; break;
    case "alert": content = <AlertPanel key={language} id={current.id!} open={(id) => open("record", id)} onDismiss={back} />; break;
    case "rights": content = <RightsQuestionPanel open={open} />; break;
    case "minimum": content = <MinimumPanel openSources={() => open("sources")} />; break;
    case "sources": content = <SourcesPanel />; break;
    case "assessment": content = <AssessmentPanel initialPeriod={period} />; break;
    case "protection": content = <ProtectionPanel />; break;
    case "contracts": content = <ContractsPanel />; break;
    case "profile": content = <ProfilePanel openPrivacy={() => open("privacy")} />; break;
    case "language":
    case "greetings":
    case "voices":
    case "accessibility": content = <PreferencesPanel section={current.section} />; break;
    case "privacy": content = <PrivacyPanel />; break;
    case "tour": content = <TourPanel key={language} onDone={back} />; break;
    case "export": content = <ExportPanel />; break;
    case "delete": content = <AccountPanel deletion openExport={() => open("export")} onClose={onClose} onBusy={setBlocking} />; break;
    case "logout": content = <AccountPanel onClose={onClose} />; break;
  }
  const title = current.section === "record" && !current.id
    ? current.context === "attendance" ? "Add Attendance" : "Add Payment"
    : sectionTitle[current.section];
  return <Modal visible transparent animationType="fade" onRequestClose={back}>
    <KeyboardAvoidingView style={q.root} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <Pressable accessibilityRole="button" accessibilityLabel={t("Close dialog")} disabled={blocking} onPress={back} style={q.backdrop} />
      <View accessibilityViewIsModal style={q.sheet}>
        <View style={[q.header, rtl && { flexDirection: "row-reverse" }]}>
          <MoneyText style={q.title}>{title}</MoneyText>
          <Pressable accessibilityRole="button" accessibilityLabel={t("Close")} disabled={blocking} onPress={back} style={q.closeButton}><Icon name="close" size={24} /></Pressable>
        </View>
        <ScrollView key={`${stack.length}:${current.section}`} keyboardShouldPersistTaps="handled" contentContainerStyle={{ paddingBottom: 12 }} style={{ maxHeight: 540 }}>
          {content}
        </ScrollView>
      </View>
    </KeyboardAvoidingView>
  </Modal>;
}

function MonthForm({ month, onSave }: { month: string; onSave: (month: string) => void }) {
  const [value, setValue] = useState(month);
  const [error, setError] = useState(false);
  return <>
    <Field label="Month (YYYY-MM)" value={value} onChange={setValue} ltr maxLength={7} />
    <MoneyButton label="Confirm" onPress={() => {
      const candidate = dateValue(value);
      if (!validDate(candidate + "-01") || candidate > pakistanToday().slice(0, 7)) return setError(true);
      onSave(candidate);
    }} />
    {error && <MoneyText accessibilityRole="alert" style={q.error}>Check the values and try again.</MoneyText>}
  </>;
}

type PageSlice<T, Cursor> = { rows: T[]; next: Cursor | null };
function Paged<T, Cursor extends number | string>({
  load, initial, empty, render,
}: {
  load: (cursor: Cursor, signal: AbortSignal) => Promise<PageSlice<T, Cursor>>;
  initial: Cursor; empty: string; render: (row: T) => React.ReactNode;
}) {
  const first = useMoneyRead("first", (signal) => load(initial, signal));
  return <MoneyRead state={first}>{(data) => <MorePages first={data} load={load} empty={empty} render={render} />}</MoneyRead>;
}

function MorePages<T, Cursor extends number | string>({
  first, load, empty, render,
}: {
  first: PageSlice<T, Cursor>; load: (cursor: Cursor, signal: AbortSignal) => Promise<PageSlice<T, Cursor>>;
  empty: string; render: (row: T) => React.ReactNode;
}) {
  const [page, setPage] = useState(first);
  const task = useMoneyTask();
  return <>
    {page.rows.length ? page.rows.map(render) : <MoneyText style={q.body}>{empty}</MoneyText>}
    {page.next !== null && <MoneyButton label="Load more" light disabled={task.busy} onPress={() => {
      const cursor = page.next!;
      void task.run(async (signal) => {
        const next = await load(cursor, signal);
        if (!signal.aborted) setPage({ rows: [...page.rows, ...next.rows], next: next.next });
      });
    }} />}
    <TaskState task={task} />
  </>;
}

export function DiaryRecordRow({ record, onPress }: { record: api.DiaryRecord; onPress: () => void }) {
  const { language, t, rtl } = useMoneyCopy();
  const date = formatDate(record.work_date ?? record.payment_date ?? "", language);
  const value = record.cash_received_pkr ?? record.amount_pkr;
  return <Pressable accessibilityRole="button" accessibilityLabel={`${t("Edit Record")} ${date}`} onPress={onPress}
    style={[q.listRow, { flexDirection: rtl ? "row-reverse" : "row", minHeight: 44, gap: 8 }]}>
    <MoneyText style={[q.body, { flex: 1 }]}>{recordKindLabel(record.kind)}</MoneyText>
    <MoneyText>{date}</MoneyText>
    {value != null && <MoneyText>{pkr(value, language)}</MoneyText>}
    <Icon name={rtl ? "chevron-left" : "chevron-right"} size={15} />
  </Pressable>;
}

function RecordList({ period, open, attendance }: { period: api.Period; open: (id: string) => void; attendance: boolean }) {
  return <Paged initial={"" as string} empty="No records for this period."
    load={async (cursor, signal) => {
      const load = attendance ? api.listAttendance : api.listDiary;
      const data = await load(period, cursor || undefined, signal);
      return { rows: data.items, next: data.next_cursor };
    }}
    render={(record) => <DiaryRecordRow key={record.record_id} record={record} onPress={() => open(record.record_id)} />} />;
}

function RecordPanel({ id, period, paid, attendance, onSaved }: {
  id?: string; period: api.Period; paid?: string; attendance?: boolean; onSaved: () => void;
}) {
  const latest = useMoneyRead(id ?? "", (signal) => api.diaryRecord(id!, signal), !!id);
  return id ? <MoneyRead state={latest}>{(record) => record.status === "deleted"
    ? <MoneyText>This record has been deleted.</MoneyText>
    : <RecordForm key={record.version} period={period} record={record} reload={latest.reload} onSaved={onSaved} />}</MoneyRead>
    : <RecordForm period={period} paid={paid} initialKind={attendance ? "work_day" : "payment"} onSaved={onSaved} />;
}

type RecordValues = {
  kind: api.RecordKind; work_date: string; payment_date: string; hours_worked: string;
  overtime_hours: string; amount_pkr: string; cash_received_pkr: string; payment_type: NonNullable<api.DiaryInput["payment_type"]> | "";
  payment_method: NonNullable<api.DiaryInput["payment_method"]> | ""; covers_from: string; covers_to: string;
  deduction_reason: string; deduction_authorized: boolean; note: string; separate_receipt: boolean;
};

function RecordForm({ record, period, paid, initialKind = "payment", receipt, extracted, reload, onSaved }: {
  record?: api.DiaryRecord; period: api.Period; paid?: string; initialKind?: api.RecordKind;
  receipt?: api.Receipt; extracted?: api.ExtractedPayment; reload?: () => void; onSaved: () => void;
}) {
  const { t } = useMoneyCopy();
  const defaultDate = period.end < pakistanToday() ? period.end : pakistanToday();
  const [values, setValues] = useState<RecordValues>({
    kind: record?.kind ?? initialKind,
    work_date: record?.work_date ?? (record ? "" : defaultDate),
    payment_date: record?.payment_date ?? record?.work_date ?? (record ? "" : extracted?.payment_date ?? defaultDate),
    hours_worked: record?.hours_worked ?? "", overtime_hours: record?.overtime_hours ?? "",
    amount_pkr: record?.amount_pkr ?? extracted?.amount_pkr ?? paid ?? "",
    cash_received_pkr: record?.cash_received_pkr ?? "",
    payment_type: record?.payment_type ?? "", payment_method: record?.payment_method ?? "",
    covers_from: record?.covers_from ?? extracted?.period_from ?? "", covers_to: record?.covers_to ?? extracted?.period_to ?? "",
    deduction_reason: record?.deduction_reason ?? "", deduction_authorized: record?.deduction_authorized ?? false,
    note: record?.note ?? "", separate_receipt: record?.separate_receipt === true,
  });
  const [job, setJob] = useState(period.employment_id ?? "");
  const jobs = useMoneyRead("record-jobs", api.listJobs, !record);
  const task = useMoneyTask();
  const keyFor = useCreateKey();
  const [review, setReview] = useState<api.DiaryInput>();
  const [deleting, setDeleting] = useState(false);
  const kind = values.kind;
  const cash = kind === "payment" || kind === "advance";
  const financial = cash || kind === "deduction";
  const time = kind === "work_day" || kind === "overtime";
  const set = <K extends keyof RecordValues>(key: K, value: RecordValues[K]) => {
    task.clear();
    setValues((previous) => ({ ...previous, [key]: value }));
  };
  const field = (key: keyof Pick<RecordValues, "work_date" | "payment_date" | "hours_worked" | "overtime_hours" | "amount_pkr" | "cash_received_pkr" | "covers_from" | "covers_to" | "deduction_reason" | "note">, label: string, ltr = true, maxLength = 120) =>
    <Field label={label} value={values[key]} onChange={(value) => set(key, value)} ltr={ltr} maxLength={maxLength} />;
  function prepare() {
    const workDate = dateValue(values.work_date);
    const paymentDate = dateValue(values.payment_date);
    const from = dateValue(values.covers_from);
    const to = dateValue(values.covers_to);
    const hours = diaryHours(values.hours_worked);
    const overtime = diaryHours(values.overtime_hours);
    const amount = decimal(values.amount_pkr);
    const actualCash = decimal(values.cash_received_pkr, 0);
    if ((cash && !validPeriod(paymentDate, paymentDate))
      || (!cash && !validPeriod(workDate, workDate))
      || (financial && !amount)
      || (kind === "overtime" && !overtime)
      || (time && ((values.hours_worked.trim() && !hours) || (values.overtime_hours.trim() && !overtime) || (hours && overtime && Number(overtime) > Number(hours))))
      || (kind === "payment" && values.cash_received_pkr.trim() && (!actualCash || Number(actualCash) > Number(amount)))
      || (!record && cash && (from || to) && !validPeriod(from, to))
      || (kind === "note" && !values.note.trim())) {
      task.fail("Check the values and try again.");
      return;
    }
    const body: api.DiaryInput = { kind, note: values.note.trim() || null };
    if (!record && job) body.employment_id = job;
    if (!cash) body.work_date = workDate;
    if (time) {
      body.hours_worked = hours;
      body.overtime_hours = overtime;
    }
    if (financial) body.amount_pkr = amount;
    if (cash) {
      body.payment_date = paymentDate;
      body.payment_method = values.payment_method || null;
      if (!record && from && to) {
        body.covers_from = from;
        body.covers_to = to;
      }
    }
    if (kind === "payment") {
      body.payment_type = values.payment_type || null;
      body.cash_received_pkr = actualCash;
      if (!record && values.separate_receipt) body.separate_receipt = true;
    }
    if (kind === "deduction") {
      body.deduction_reason = values.deduction_reason.trim() || null;
      body.deduction_authorized = values.deduction_authorized;
    }
    if (receipt) body.evidence_ids = [receipt.evidence_id];
    task.clear();
    setReview(body);
  }
  function save() {
    if (!review) return;
    const { kind: _kind, employment_id: _job, covers_from: _from, covers_to: _to, ...edit } = review;
    const key = record ? "" : keyFor(review);
    void task.run(async (signal) => {
      if (record) await api.editDiary(record, edit, signal);
      else await api.createDiary(review, key, signal);
      if (!signal.aborted) { api.refreshMoney("diary"); onSaved(); }
    });
  }
  function remove() {
    if (!record) return;
    void task.run(async (signal) => {
      await api.deleteDiary(record, signal);
      if (!signal.aborted) { api.refreshMoney("diary"); onSaved(); }
    });
  }
  const taskState = <TaskState task={task} reload={reload} />;
  if (deleting) return <>
    <MoneyText>Deleting this record will update your ledger.</MoneyText>
    <MoneyButton label="Confirm record deletion" danger onPress={remove} disabled={task.busy || task.conflict} />
    <MoneyButton label="Cancel" light disabled={task.busy} onPress={() => { task.clear(); setDeleting(false); }} />
    {taskState}
  </>;
  if (review) return <>
    <MoneyText>Review these details before saving.</MoneyText>
    <MoneyText style={q.inputLabel}>{recordKindLabel(review.kind)}</MoneyText>
    <Details values={[
      ["Work date", review.work_date], ["Payment date", review.payment_date],
      ["Amount (PKR)", review.amount_pkr], ["Cash received (PKR)", review.cash_received_pkr],
      ["Coverage start", review.covers_from], ["Coverage end", review.covers_to],
      ["Payment type", optionLabel(paymentTypes, review.payment_type) && t(optionLabel(paymentTypes, review.payment_type)!)],
      ["Payment method", optionLabel(methods, review.payment_method) && t(optionLabel(methods, review.payment_method)!)],
      ["Hours worked", review.hours_worked], ["Overtime hours", review.overtime_hours],
      ["Deduction reason", review.deduction_reason], ["Authorized deduction", review.deduction_authorized == null ? null : t(review.deduction_authorized ? "Yes" : "No")],
      ["This is a separate receipt", review.separate_receipt ? t("Yes") : null],
      ["Note", review.note], ["Linked receipt", receipt ? receipt.title || t("Receipt") : null],
    ]} />
    <MoneyButton label="Confirm Record" onPress={save} disabled={task.busy || task.conflict} />
    <MoneyButton label="Edit Record" light onPress={() => { task.clear(); setReview(undefined); }} disabled={task.busy || task.conflict} />
    {taskState}
  </>;
  return <>
    {!record && !receipt && <Choices label="Record type" options={recordKinds} value={kind} onChange={(value) => set("kind", value)} />}
    {!record && <MoneyRead state={jobs}>{(data) => data.length > 0 && <JobChoices jobs={data} value={job} onChange={setJob} />}</MoneyRead>}
    {cash ? field("payment_date", "Payment date") : field("work_date", "Work date")}
    {financial && field("amount_pkr", "Amount (PKR)")}
    {kind === "payment" && <>
      {field("cash_received_pkr", "Cash received (PKR)")}
      <Choices label="Payment type" options={[["", "None selected"], ...paymentTypes]} value={values.payment_type} onChange={(value) => set("payment_type", value)} />
      {!record && <Toggle label="This is a separate receipt" value={values.separate_receipt} onChange={(value) => set("separate_receipt", value)} />}
    </>}
    {cash && <>
      <Choices label="Payment method" options={[["", "None selected"], ...methods]} value={values.payment_method} onChange={(value) => set("payment_method", value)} />
      {record ? <Details values={[["Coverage start", record.covers_from], ["Coverage end", record.covers_to]]} /> : <>
        {field("covers_from", "Coverage start")}{field("covers_to", "Coverage end")}
      </>}
    </>}
    {time && <>{field("hours_worked", "Hours worked")}{field("overtime_hours", "Overtime hours")}</>}
    {kind === "deduction" && <>
      {field("deduction_reason", "Deduction reason", false, 200)}
      <Toggle label="Authorized deduction" value={values.deduction_authorized} onChange={(value) => set("deduction_authorized", value)} />
    </>}
    {field("note", "Note", false, 500)}
    <MoneyButton label="Review Record" onPress={prepare} disabled={jobs.loading || !!jobs.error} />
    {record && <MoneyButton label="Delete Record" danger onPress={() => setDeleting(true)} />}
    {taskState}
  </>;
}

function AlertList({ open }: { open: (id: string) => void }) {
  const { locale: language } = useLocale();
  const list = useMoneyRead("alerts:" + language, api.alerts, true, true);
  return <MoneyRead state={list}>{(rows) => {
    const visible = rows.filter(({ status }) => status === "active" || status === "read");
    return visible.length ? visible.map((row) => <AlertRow key={row.alert_id} alert={row} open={open} />)
      : <MoneyText>No active or read wage alerts.</MoneyText>;
  }}</MoneyRead>;
}

export function AlertRow({ alert, open }: { alert: api.Alert; open: (id: string) => void }) {
  const { rtl, t } = useMoneyCopy();
  return <Pressable onPress={() => open(alert.alert_id)} accessibilityRole="button" accessibilityLabel={t(alert.title)}
    style={[q.listRow, { flexDirection: rtl ? "row-reverse" : "row", minHeight: 44, gap: 8 }]}>
    <MoneyText style={[q.body, { flex: 1 }]}>{alert.title}</MoneyText>
    <Icon name={rtl ? "chevron-left" : "chevron-right"} size={15} />
  </Pressable>;
}

function AlertPanel({ id, open, onDismiss }: { id: string; open: (id: string) => void; onDismiss: () => void }) {
  const { language, t } = useMoneyCopy();
  const read = useMoneyRead(id + ":" + language, (signal) => api.alert(id, signal));
  const [updated, setUpdated] = useState<api.Alert>();
  const task = useMoneyTask();
  return <MoneyRead state={read}>{(server) => {
    const alert = updated ?? server;
    const change = (action: "read" | "dismiss") => void task.run(async (signal) => {
      const row = await api.resolveAlert(id, action, signal);
      if (signal.aborted) return;
      setUpdated(row);
      api.refreshMoney("alerts");
      if (action === "dismiss") onDismiss();
    });
    return <>
      <MoneyText style={q.title}>{alert.title}</MoneyText>
      <MoneyText style={q.body}>{alert.message}</MoneyText>
      <Details values={[["Amount (PKR)", alert.amount_pkr && pkr(alert.amount_pkr, language)]]} />
      {alert.status === "active" && <MoneyButton label="Mark read" onPress={() => change("read")} disabled={task.busy} />}
      {(alert.status === "active" || alert.status === "read") && <MoneyButton label="Dismiss alert" light onPress={() => change("dismiss")} disabled={task.busy} />}
      {alert.record_ids.length > 0 && <MoneyText style={q.inputLabel}>Related records</MoneyText>}
      {alert.record_ids.map((id, i) => <MoneyButton key={id} label={`${t("Edit Record")} ${i + 1}`} light onPress={() => open(id)} />)}
      <TaskState task={task} />
    </>;
  }}</MoneyRead>;
}

const reportKinds: Choice<api.ReportKind>[] = [
  ["daily_statement", "Daily statement"], ["weekly_wages", "Weekly wages"],
  ["monthly_earnings", "Monthly Earnings"], ["attendance", "Attendance"],
  ["outstanding", "Outstanding"], ["discrepancies", "Wage discrepancies"],
];

function PeriodFields({ start, end, onStart, onEnd }: {
  start: string; end: string; onStart: (value: string) => void; onEnd: (value: string) => void;
}) {
  return <><Field label="Start date" value={start} onChange={onStart} ltr maxLength={10} />
    <Field label="End date" value={end} onChange={onEnd} ltr maxLength={10} /></>;
}

function ReportsPanel({ initialPeriod }: { initialPeriod: api.Period }) {
  const { language, t } = useMoneyCopy();
  const [start, setStart] = useState(initialPeriod.start);
  const [end, setEnd] = useState(initialPeriod.end);
  const [job, setJob] = useState(initialPeriod.employment_id ?? "");
  const [kind, setKind] = useState<api.ReportKind>("monthly_earnings");
  const [format, setFormat] = useState<api.ReportFormat>("pdf");
  const [includeName, setIncludeName] = useState(false);
  const [generated, setGenerated] = useState<api.Report>();
  const [revision, setRevision] = useState(0);
  const jobs = useMoneyRead("report-jobs", api.listJobs);
  const keyFor = useCreateKey();
  const task = useMoneyTask();
  const download = useMoneyTask();
  function generate() {
    const body = { start: dateValue(start), end: dateValue(end), employment_id: job || undefined, kind, language, include_worker_name: includeName };
    if (!validPeriod(body.start, body.end)) return task.fail("Check the values and try again.");
    const key = keyFor({ body, format, revision });
    void task.run(async (signal) => {
      const result = await api.generateReport(body, format, key, signal);
      if (!signal.aborted) { setGenerated(result); setRevision((value) => value + 1); }
    });
  }
  function save(report: api.Report) {
    void download.run(async (signal) => {
      const response = await api.downloadReport(report.report_id, signal);
      await downloadPrivate(response, `haqmera-${report.kind}-${report.start}.${report.format}`, [report.format === "csv" ? "text/csv" : "application/pdf"], signal);
    });
  }
  return <>
    <Choices label="Report type" options={reportKinds} value={kind} onChange={setKind} />
    <PeriodFields start={start} end={end} onStart={setStart} onEnd={setEnd} />
    <MoneyRead state={jobs}>{(data) => data.length > 0 && <JobChoices jobs={data} value={job} onChange={setJob} />}</MoneyRead>
    <Choices label="Download" options={[["pdf", "PDF"], ["csv", "CSV"]]} value={format} onChange={setFormat} />
    <Toggle label="Include my name" value={includeName} onChange={setIncludeName} />
    <MoneyButton label="Generate report" onPress={generate} disabled={task.busy || jobs.loading || !!jobs.error} />
    <TaskState task={task} />
    {generated && <MoneyButton label={`${t("Download")} ${generated.format.toUpperCase()}`} onPress={() => save(generated)} disabled={download.busy} />}
    <MoneyText style={q.inputLabel}>Saved reports</MoneyText>
    <Paged key={revision} initial={"" as string} empty="No saved reports."
      load={async (cursor, signal) => {
        const result = await api.reports(cursor || undefined, signal);
        return { rows: result.items, next: result.next_cursor };
      }}
      render={(report) => <View key={report.report_id} style={q.moneyDetail}>
        <MoneyText>{optionLabel(reportKinds, report.kind) ?? "Download Report"}</MoneyText>
        <MoneyText translateContent={false}>{`${formatDate(report.start, language)} – ${formatDate(report.end, language)}`}</MoneyText>
        <MoneyButton label={`${t("Download")} ${report.format.toUpperCase()} · ${formatDate(report.start, language)}`} onPress={() => save(report)} light disabled={download.busy} />
      </View>} />
    <TaskState task={download} cancel />
  </>;
}

const extensions: Record<string, string> = { "application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp" };
function ReceiptPanel({ period }: { period: api.Period }) {
  const { t } = useMoneyCopy();
  const [file, setFile] = useState<ReceiptFile | null>(null);
  const fileRef = useRef<ReceiptFile | null>(null);
  const mounted = useRef(true);
  const [receipt, setReceipt] = useState<api.Receipt>();
  const [revision, setRevision] = useState(0);
  const [extract, setExtract] = useState<{ receipt: api.Receipt; payment: api.ExtractedPayment }>();
  const [prepare, setPrepare] = useState(false);
  const task = useMoneyTask();
  const key = useCreateKey();
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (fileRef.current) forgetFiles([fileRef.current.uri]);
    };
  }, []);
  function clearFile() {
    if (fileRef.current) forgetFiles([fileRef.current.uri]);
    fileRef.current = null;
    setFile(null);
  }
  async function choose() {
    task.clear();
    try {
      const selection = await pickReceipt();
      if (!selection) return;
      if (!mounted.current) { forgetFiles([selection.uri]); return; }
      clearFile();
      setReceipt(undefined);
      fileRef.current = selection;
      setFile(selection);
    } catch (error) {
      if (mounted.current) task.fail(failureKey(error));
    }
  }
  function upload() {
    const selected = file;
    if (!selected) return;
    // Choosing another file is a new operation even when its visible metadata matches.
    const id = key(selected.uri);
    void task.run(async (signal) => {
      const saved = await api.uploadReceipt(receiptForm(selected), id, signal);
      if (signal.aborted) return;
      clearFile();
      setReceipt(saved);
      setRevision((value) => value + 1);
    });
  }
  function readPayment(row: api.Receipt) {
    void task.run(async (signal) => {
      const result = await api.extractReceipt(row.evidence_id, signal);
      if (!signal.aborted) setExtract({ receipt: row, payment: result.payment });
    }, { retry: false });
  }
  function download(row: api.Receipt) {
    void task.run(async (signal) => {
      const { url } = await api.receiptLink(row.evidence_id, signal);
      const extension = extensions[row.content_type];
      if (!extension) throw new Error("DOWNLOAD_UNAVAILABLE");
      if (url.startsWith("/")) {
        const target = new URL(url, "https://local.invalid");
        const token = target.searchParams.get("token");
        if (target.origin !== "https://local.invalid" || target.pathname !== `/api/v1/evidence/${encodeURIComponent(row.evidence_id)}/download` || !token) throw new Error("DOWNLOAD_UNAVAILABLE");
        await downloadPrivate(await api.downloadReceipt(row.evidence_id, token, signal), `haqmera-receipt.${extension}`, [row.content_type], signal);
        return;
      }
      const target = new URL(url);
      if (target.protocol !== "https:" || target.hostname !== "storage.googleapis.com") throw new Error("DOWNLOAD_UNAVAILABLE");
      if (!signal.aborted) await Linking.openURL(target.href);
    });
  }
  if (extract && prepare) return <RecordForm period={period} receipt={extract.receipt} extracted={extract.payment} onSaved={() => { setExtract(undefined); setPrepare(false); }} />;
  if (extract) {
    const { payment } = extract;
    return <>
      <MoneyText style={q.title}>Review extracted payment</MoneyText>
      <MoneyText>Check each extracted value before recording it.</MoneyText>
      <Details values={[
        ["Amount (PKR)", payment.amount_pkr], ["Payment date", payment.payment_date],
        ["Coverage start", payment.period_from], ["Coverage end", payment.period_to],
        ["Extraction confidence", t(({ high: "High", medium: "Medium", low: "Low" } as const)[payment.confidence])],
      ]} />
      {payment.warnings.map((warning, index) => <MoneyText key={index} translateContent={false}>{warning}</MoneyText>)}
      <MoneyButton label="Use in payment draft" onPress={() => setPrepare(true)} />
      <MoneyButton label="Cancel" light onPress={() => setExtract(undefined)} />
    </>;
  }
  return <>
    <MoneyText style={q.note}>Choose a JPEG, PNG, WebP or PDF file up to 10 MB.</MoneyText>
    <MoneyButton label="Select receipt" onPress={() => { void choose(); }} disabled={task.busy} />
    {file && <>
      <MoneyText translateContent={false}>{file.name}</MoneyText>
      <MoneyButton label="Preview receipt" light disabled={task.busy} onPress={() => void task.run(async () => viewFile(file.uri, file.mimeType!))} />
      <MoneyButton label="Upload selected receipt" disabled={task.busy} onPress={upload} />
    </>}
    {receipt && <View accessibilityLiveRegion="polite">
      <MoneyText>Receipt uploaded.</MoneyText>
      <MoneyButton label="Read payment details" light disabled={task.busy} onPress={() => readPayment(receipt)} />
    </View>}
    <TaskState task={task} cancel />
    <MoneyText style={q.inputLabel}>Saved receipts</MoneyText>
    <Paged key={revision} initial={"" as string} empty="No saved receipts."
      load={async (cursor, signal) => {
        const data = await api.receipts(cursor || undefined, signal);
        return { rows: data.items, next: data.next_cursor };
      }}
      render={(row) => <View key={row.evidence_id} style={q.moneyDetail}>
        <MoneyText translateContent={false}>{row.title ?? t("Receipt")}</MoneyText>
        <MoneyText>{row.created_at.slice(0, 10)}</MoneyText>
        <MoneyButton label="Download" light disabled={task.busy} onPress={() => download(row)} />
        {row.evidence_id !== receipt?.evidence_id && <MoneyButton label="Read payment details" light disabled={task.busy} onPress={() => readPayment(row)} />}
      </View>} />
  </>;
}

const verifiedLabel = { verified: "Verified", unverified: "Unverified", withdrawn: "Withdrawn", superseded: "Superseded" } as const;
const claimLabel: Record<api.ClaimKind, string> = {
  verified_provision: "Verified provision", user_term: "Reported terms",
  potential_concern: "Potential concern", missing_information: "Missing information", general_guidance: "General guidance",
};

function ExternalButton({ label, url }: { label: string; url?: string | null }) {
  const [error, setError] = useState(false);
  if (!url || !/^https:\/\//i.test(url) && !/^tel:\+?[\d ()-]{2,36}$/.test(url)) return null;
  return <>
    <MoneyButton label={label} light onPress={() => {
      setError(false);
      void Linking.openURL(url).catch(() => setError(true));
    }} />
    {error && <MoneyText accessibilityRole="alert" style={q.error}>Contact could not be opened.</MoneyText>}
  </>;
}

function Citations({ sources }: { sources: api.Citation[] }) {
  const { t } = useMoneyCopy();
  return <>{sources.map((source, index) => <View key={`${source.source_id}:${source.section_ref ?? index}`} style={q.moneyDetail}>
    <MoneyText style={q.inputLabel} translateContent={false}>{source.title}</MoneyText>
    <Details values={[
      ["Jurisdiction", t(jurisdictionLabel(source.jurisdiction))],
      ["Verification", t(verifiedLabel[source.verification_status] ?? "Unverified")],
      ["Section", source.section_ref], ["Effective from", source.effective_date], ["Last verified", source.last_verified],
    ]} />
    <ExternalButton label="Official source" url={source.official_url} />
  </View>)}</>;
}

function RightsQuestionPanel({ open }: { open: (section: MoneySection) => void }) {
  const { language } = useMoneyCopy();
  const [question, setQuestion] = useState("");
  const session = useRef<string | undefined>(undefined);
  const [submitted, setSubmitted] = useState({ text: "", revision: 0 });
  const response = useMoneyRead(`rights:${language}:${submitted.revision}`, async (signal) => {
    const sessionId = session.current ?? (await api.startSession(newIdempotencyKey(), signal)).session_id;
    signal.throwIfAborted();
    session.current = sessionId;
    try {
      return await api.askRights(sessionId, submitted.text, language, "text", signal);
    } catch (error) {
      if (!signal.aborted && error instanceof ApiError && error.status === 404) session.current = undefined;
      throw error;
    }
  }, !!submitted.text);
  const answer = response.data;
  function submit() {
    setSubmitted((previous) => ({ text: question.trim(), revision: previous.revision + 1 }));
  }
  const safety = answer?.results.find((item) => item.next_action === "contact_human");
  const failed = answer && (["failed", "permission_denied", "feature_not_implemented"].includes(answer.status)
    || answer.results.some((item) => !!item.error_code && !item.data.answer));
  return <>
    <Field label="Your question" value={question} onChange={setQuestion} multiline maxLength={4000} />
    <MoneyButton label="Ask about rights" onPress={submit} disabled={response.loading} />
    {submitted.revision > 0 && !submitted.text && <MoneyText accessibilityRole="alert">Check the values and try again.</MoneyText>}
    {!!submitted.text && <MoneyRead state={response}>{() => null}</MoneyRead>}
    {answer && !safety && <>
      {answer.message && <MoneyText translateContent={false} accessibilityRole={failed ? "alert" : undefined}>{answer.message}</MoneyText>}
      {answer.results.flatMap((result, index) => result.data.answer ? [<RightsAnswerView key={index} answer={result.data.answer} />] : [])}
    </>}
    {answer && safety && <>
      <MoneyText style={q.title}>Urgent safety guidance</MoneyText>
      <MoneyText accessibilityRole="alert" translateContent={false}>{answer.message}</MoneyText>
      <ExternalButton label="Call police" url={safety.data.emergency_numbers?.police ? `tel:${safety.data.emergency_numbers.police}` : undefined} />
      <ExternalButton label="Call rescue" url={safety.data.emergency_numbers?.rescue ? `tel:${safety.data.emergency_numbers.rescue}` : undefined} />
      <MoneyButton label="Protection resources" light onPress={() => open("protection")} />
    </>}
    <MoneyButton label="Official sources" light onPress={() => open("sources")} />
    <MoneyButton label="Rights assessment" light onPress={() => open("assessment")} />
  </>;
}

function RightsAnswerView({ answer }: { answer: api.RightsAnswer }) {
  const { t } = useMoneyCopy();
  return <>
    {answer.jurisdiction && <Details values={[["Jurisdiction", t(jurisdictionLabel(answer.jurisdiction))]]} />}
    {answer.claims.map((claim, index) => {
      const verified = claim.kind === "verified_provision" && claim.citations.some((item) => item.verification_status === "verified");
      return <View key={index} style={q.moneyDetail}>
        <MoneyText style={q.inputLabel}>{claim.kind === "verified_provision" && !verified ? "Potential concern" : claimLabel[claim.kind] ?? "General guidance"}</MoneyText>
        <MoneyText translateContent={false} style={q.body}>{claim.text}</MoneyText>
        <Citations sources={claim.citations} />
      </View>;
    })}
    <MoneyText translateContent={false} style={q.note}>{answer.disclaimer}</MoneyText>
  </>;
}

function JurisdictionChoices({ value, onChange }: { value: api.Jurisdiction | ""; onChange: (value: api.Jurisdiction | "") => void }) {
  return <Choices label="Jurisdiction" options={[["", "All jurisdictions"], ...jurisdictions]} value={value} onChange={onChange} />;
}

function SourcesPanel() {
  const [jurisdiction, setJurisdiction] = useState<api.Jurisdiction | "">("");
  const [unverified, setUnverified] = useState(false);
  return <>
    <JurisdictionChoices value={jurisdiction} onChange={setJurisdiction} />
    <Toggle label="Include unverified sources" value={unverified} onChange={setUnverified} />
    <Paged key={`${jurisdiction}:${unverified}`} initial={0 as number} empty="No sources found."
      load={async (offset, signal) => {
        const result = await api.legalSources(jurisdiction || undefined, unverified, offset, signal);
        return { rows: result.items, next: result.next_offset };
      }}
      render={(source) => <View key={source.source_id} style={q.moneyDetail}>
        <Citations sources={[source]} />
        <MoneyText translateContent={false}>{source.issuing_authority}</MoneyText>
        {source.verification_note && <MoneyText style={q.note} translateContent={false}>{source.verification_note}</MoneyText>}
      </View>} />
  </>;
}

function MinimumPanel({ openSources }: { openSources: () => void }) {
  const jobs = useMoneyRead("minimum-jobs", api.listJobs);
  const [chosen, setChosen] = useState<api.Jurisdiction>();
  const [date, setDate] = useState(pakistanToday());
  const [query, setQuery] = useState<{ jurisdiction: api.Jurisdiction; date: string }>();
  const [invalid, setInvalid] = useState(false);
  const { language, t } = useMoneyCopy();
  const defaultJurisdiction = jobs.data?.find((job) => job.is_primary)?.province;
  const jurisdiction = chosen ?? defaultJurisdiction;
  const result = useMoneyRead(JSON.stringify(query), (signal) => api.minimumWage(query!.jurisdiction, query!.date, signal), !!query);
  return <>
    <MoneyRead state={jobs}>{() => null}</MoneyRead>
    <Choices label="Jurisdiction" options={jurisdictions} value={jurisdiction ?? ""} onChange={(value) => {
      if (value) setChosen(value);
    }} />
    <Field label="Date (YYYY-MM-DD)" value={date} onChange={setDate} ltr maxLength={10} />
    <MoneyButton label="Check verified rate" disabled={!jurisdiction} onPress={() => {
      const value = dateValue(date);
      setInvalid(!validDate(value));
      if (jurisdiction && validDate(value)) {
        if (query?.date === value && query.jurisdiction === jurisdiction) result.reload();
        else setQuery({ jurisdiction, date: value });
      }
    }} />
    {invalid && <MoneyText accessibilityRole="alert" style={q.error}>Check the values and try again.</MoneyText>}
    <MoneyRead state={result}>{(rate) => rate?.citation.verification_status === "verified" ? <>
      <MoneyText translateContent={false}>{rate.applies_to}</MoneyText>
      <Details values={[
        ["Monthly", rate.monthly_pkr == null ? null : pkr(rate.monthly_pkr, language)],
        ["Daily", rate.daily_pkr == null ? null : pkr(rate.daily_pkr, language)],
        ["Hourly", rate.hourly_pkr == null ? null : pkr(rate.hourly_pkr, language)],
        ["Effective from", rate.effective_from], ["Effective until", rate.effective_to],
      ]} />
      <Citations sources={[rate.citation]} />
    </> : <MoneyText>No verified minimum wage was found for this date and jurisdiction.</MoneyText>}</MoneyRead>
    <MoneyButton label="Official sources" light onPress={openSources} />
  </>;
}

function AssessmentPanel({ initialPeriod }: { initialPeriod: api.Period }) {
  const { language, t } = useMoneyCopy();
  const [start, setStart] = useState(initialPeriod.start);
  const [end, setEnd] = useState(initialPeriod.end);
  const [job, setJob] = useState(initialPeriod.employment_id ?? "");
  const [period, setPeriod] = useState<api.Period>();
  const [saved, setSaved] = useState<{ language: Locale; data: api.Assessment; period: api.Period }>();
  const jobs = useMoneyRead("assessment-jobs", api.listJobs);
  const task = useMoneyTask();
  const preview = useMoneyRead(`assessment:${language}:${JSON.stringify(period)}`,
    (signal) => api.previewAssessment(period!, language, signal), !!period);
  const currentSave = saved && saved.period === period ? saved : undefined;
  const shown = currentSave?.language === language ? currentSave.data : preview.data;
  function change(update: () => void) {
    task.clear();
    setPeriod(undefined);
    setSaved(undefined);
    update();
  }
  function load() {
    const next = { start: dateValue(start), end: dateValue(end), employment_id: job || undefined };
    if (!validPeriod(next.start, next.end)) return task.fail("Check the values and try again.");
    task.clear();
    setSaved(undefined);
    if (period?.start === next.start && period?.end === next.end && period?.employment_id === next.employment_id) preview.reload();
    else setPeriod(next);
  }
  function save() {
    if (!period) return;
    void task.run(async (signal) => {
      const data = await api.saveAssessment(period, language, newIdempotencyKey(), signal);
      if (!signal.aborted) setSaved({ data, language, period });
    }, { retry: false, ambiguous: "The assessment save could not be verified." });
  }
  const basis = { contractual: "Contractual concern", legal_requirement: "Potential legal concern", record_gap: "Record gap" } as const;
  return <>
    <PeriodFields start={start} end={end} onStart={(value) => change(() => setStart(value))} onEnd={(value) => change(() => setEnd(value))} />
    <MoneyRead state={jobs}>{(data) => data.length > 0 && <JobChoices jobs={data} value={job} onChange={(value) => change(() => setJob(value))} />}</MoneyRead>
    <MoneyButton label="Preview assessment" onPress={load} disabled={task.busy || preview.loading || jobs.loading || !!jobs.error} />
    {period && !shown && <MoneyRead state={preview}>{() => null}</MoneyRead>}
    {shown && <>
      {shown.concerns.length === 0 && !shown.missing.length && <MoneyText>No concerns reported for this period.</MoneyText>}
      {shown.concerns.map((concern) => <View key={concern.concern_id} style={q.moneyDetail}>
        <MoneyText style={q.inputLabel}>{basis[concern.basis]}</MoneyText>
        <MoneyText translateContent={false}>{shown.concern_text[concern.message_key]}</MoneyText>
        {concern.amount_pkr != null && <MoneyText>{pkr(concern.amount_pkr, language)}</MoneyText>}
        <Citations sources={concern.citations} />
      </View>)}
      {shown.missing.length > 0 && <MoneyText style={q.inputLabel}>Missing information</MoneyText>}
      <ServerList values={shown.missing_text} />
      <ServerList values={shown.next_action_text} />
      <Citations sources={shown.citations} />
      {currentSave ? <MoneyText accessibilityLiveRegion="polite">Assessment saved.</MoneyText>
        : <MoneyButton label="Save assessment" light onPress={save} disabled={task.busy || task.error === "The assessment save could not be verified."} />}
    </>}
    <TaskState task={task} />
  </>;
}

function ServerList({ values }: { values: api.LocalizedLabels }) {
  return <>{Object.entries(values).map(([key, value]) => <MoneyText key={key} translateContent={false} style={q.body}>{value}</MoneyText>)}</>;
}

function AuthorityRow({ item }: { item: api.Authority }) {
  const { language, t } = useMoneyCopy();
  if (item.verification_status !== "verified") return null;
  return <View style={q.moneyDetail}>
    <MoneyText style={q.inputLabel} translateContent={false}>{language === "en" ? item.name : item.name_ur || item.name}</MoneyText>
    <Details values={[["Jurisdiction", t(jurisdictionLabel(item.jurisdiction))], ["Last verified", item.last_verified]]} />
    <ExternalButton label={item.phone ? `${t("Call")} ${item.phone}` : "Call"} url={item.phone ? `tel:${item.phone}` : null} />
    <ExternalButton label="Official source" url={item.portal_url ?? item.source_url} />
  </View>;
}

const protectionIssues: Choice<api.ProtectionIssue>[] = [
  ["unpaid_wages", "Unpaid wages"], ["unfair_deductions", "Unfair deductions"], ["unsafe_conditions", "Unsafe conditions"],
  ["harassment", "Harassment"], ["threats", "Threats"], ["forced_labour", "Forced labour"], ["other", "Other"],
];
const protectionFlags = {
  immediate_danger: "Immediate danger", documents_withheld: "Documents withheld", movement_restricted: "Movement restricted",
  debt_to_employer: "Debt to employer", debt_used_to_compel_work: "Debt used to compel work",
} as const;

function ProtectionPanel() {
  const { language } = useMoneyCopy();
  const [jurisdiction, setJurisdiction] = useState<api.Jurisdiction | "">("");
  const [issue, setIssue] = useState<api.ProtectionIssue | "">("");
  const [flags, setFlags] = useState({ immediate_danger: false, documents_withheld: false, movement_restricted: false, debt_to_employer: false, debt_used_to_compel_work: false });
  const [checked, setChecked] = useState(false);
  const response = useMoneyRead(`protection:${language}:${jurisdiction}:${issue}:${JSON.stringify(flags)}`,
    (signal) => api.assessProtection(issue as api.ProtectionIssue, flags, jurisdiction || undefined, language, signal),
    checked && !!issue);
  const result = response.data;
  function assess() {
    if (checked) response.reload();
    else setChecked(true);
  }
  return <>
    <JurisdictionChoices value={jurisdiction} onChange={(value) => { setJurisdiction(value); setChecked(false); }} />
    <MoneyText style={q.title}>Protection assessment</MoneyText>
    <Choices label="Issue" options={protectionIssues} value={issue} onChange={(value) => { setIssue(value); setChecked(false); }} />
    {(Object.keys(protectionFlags) as (keyof typeof protectionFlags)[]).map((key) =>
      <Toggle key={key} label={protectionFlags[key]} value={flags[key]} onChange={(value) => { setFlags({ ...flags, [key]: value }); setChecked(false); }} />)}
    <MoneyButton label="Check protection options" disabled={!issue || response.loading} onPress={assess} />
    {checked && <MoneyRead state={response}>{() => null}</MoneyRead>}
    {result && <View accessibilityLiveRegion="polite">
      {result.urgent && <MoneyText accessibilityRole="alert" style={q.title}>Urgent safety guidance</MoneyText>}
      <ServerList values={result.question_text} /><ServerList values={result.option_text} /><ServerList values={result.documentation_tip_text} />
      {result.referrals.map((item) => <AuthorityRow key={item.authority_id} item={item} />)}
    </View>}
    <MoneyText style={q.title}>Protection resources</MoneyText>
    <Paged key={jurisdiction} initial={0 as number} empty="No verified resources found."
      load={async (offset, signal) => {
        const data = await api.protectionResources(jurisdiction || undefined, offset, signal);
        return { rows: data.items.filter((item) => item.verification_status === "verified"), next: data.next_offset };
      }}
      render={(item) => <AuthorityRow key={item.authority_id} item={item} />} />
  </>;
}

function ContractsPanel() {
  const [mode, setMode] = useState<string>();
  const list = useMoneyRead("contracts", api.contracts, mode === undefined);
  const current = useMoneyRead(mode ?? "", (signal) => api.contract(mode!, signal), !!mode);
  const { t } = useMoneyCopy();
  if (mode === "") return <ContractEditor back={() => { setMode(undefined); list.reload(); }} onSaved={(value) => setMode(value.contract_id)} />;
  if (mode) return <>
    <MoneyButton label="Saved contracts" light onPress={() => { setMode(undefined); list.reload(); }} />
    <MoneyRead state={current}>{(item) => <ContractDetail key={item.current_version} contract={item} reload={current.reload} />}</MoneyRead>
  </>;
  return <>
    <MoneyButton label="Create Employment Contract" onPress={() => setMode("")} />
    <MoneyRead state={list}>{(rows) => rows.length ? rows.map((item) => {
      const fields = item.versions.find((version) => version.version === item.current_version)?.fields;
      return <MoneyButton label={`${fields?.job_title ?? t("Contract draft")} · ${t("Version")} ${item.current_version}`}
        key={item.contract_id} light onPress={() => setMode(item.contract_id)} />;
    }) : <MoneyText>No saved contracts.</MoneyText>}</MoneyRead>
  </>;
}

function ContractDetail({ contract, reload }: { contract: api.Contract; reload: () => void }) {
  const { language, t } = useMoneyCopy();
  const [version, setVersion] = useState(String(contract.current_version));
  const [editing, setEditing] = useState(false);
  const [explainVersion, setExplainVersion] = useState<number>();
  const [evidenceSaved, setEvidenceSaved] = useState(false);
  const task = useMoneyTask();
  const shown = contract.versions.find((item) => item.version === Number(version));
  const wantsExplanation = explainVersion !== undefined && explainVersion === shown?.version && !editing;
  const explanation = useMoneyRead(`explanation:${contract.contract_id}:${explainVersion}:${language}`,
    (signal) => api.explainContract(contract.contract_id, explainVersion!, language, signal), wantsExplanation);
  if (editing) return <ContractEditor contract={contract} reload={reload} back={() => setEditing(false)} onSaved={reload} />;
  return <>
    <MoneyText style={q.title}>Unsigned draft</MoneyText>
    <Choices label="Version" options={contract.versions.map(({ version }) => [String(version), String(version)] as const)}
      value={version} onChange={(value) => { setVersion(value); setExplainVersion(undefined); setEvidenceSaved(false); task.clear(); }} />
    {shown && <>
      <Details values={[
        ["Document language", t(shown.language === "en" ? "English" : "Urdu")],
        ["Worker name", shown.fields.worker_name], ["Employer", shown.fields.employer_name],
        ["Job title", shown.fields.job_title], ["Work location", shown.fields.work_location],
        ["Start date", shown.fields.start_date], ["Amount (PKR)", shown.fields.rate_pkr],
      ]} />
      <MoneyButton label="Download Contract" disabled={task.busy} onPress={() => void task.run(async (signal) => {
        const response = await api.contractPdf(contract.contract_id, shown.version, signal);
        await downloadPrivate(response, `haqmera-contract-v${shown.version}.pdf`, ["application/pdf"], signal);
      })} />
      <MoneyButton label="Contract explanation" light disabled={task.busy || explanation.loading} onPress={() => {
        if (wantsExplanation) explanation.reload();
        else setExplainVersion(shown.version);
      }} />
      {wantsExplanation && <MoneyRead state={explanation}>{({ text }) => (
        <MoneyText style={q.body} translateContent={false}>{text}</MoneyText>
      )}</MoneyRead>}
      {shown.version === contract.current_version && contract.status === "draft" && <>
        <MoneyButton label="Edit contract" light onPress={() => setEditing(true)} disabled={task.busy} />
        <MoneyButton label="Save PDF to evidence vault" light disabled={task.busy} onPress={() => void task.run(async (signal) => {
          await api.contractToEvidence(contract.contract_id, shown.version, newIdempotencyKey(), signal);
          if (!signal.aborted) setEvidenceSaved(true);
        })} />
        {evidenceSaved && <MoneyText accessibilityLiveRegion="polite">Saved.</MoneyText>}
      </>}
    </>}
    <TaskState task={task} />
  </>;
}

const contractFields = [
  ["worker_name", "Worker name", 120], ["employer_name", "Employer", 160], ["employer_address", "Employer address", 300],
  ["job_title", "Job title", 120], ["occupation", "Occupation", 120], ["work_location", "Work location", 200],
  ["rate_pkr", "Amount (PKR)", 14, true], ["payment_schedule", "Payment schedule", 200],
  ["hours_per_day", "Standard hours per day", 5, true], ["days_per_week", "Days per week", 1, true],
  ["start_date", "Start date", 10, true], ["duties", "Duties", 1000], ["leave_terms", "Leave terms", 600], ["additional_terms", "Additional terms", 1000],
] as const;
type ContractFieldKey = typeof contractFields[number][0];

function ContractEditor({ contract, reload, back, onSaved }: {
  contract?: api.Contract; reload?: () => void; back: () => void; onSaved: (contract: api.Contract) => void;
}) {
  const { language, t } = useMoneyCopy();
  const current = contract?.versions.find((version) => version.version === contract.current_version);
  const [fields, setFields] = useState<Partial<Record<ContractFieldKey, string>>>(() => Object.fromEntries(contractFields.map(([key]) => {
    const value = current?.fields[key];
    return [key, Array.isArray(value) ? value.join("\n") : value == null ? "" : String(value)];
  })));
  const [docLanguage, setDocLanguage] = useState<"en" | "ur">(current?.language ?? (language === "en" ? "en" : "ur"));
  const [arrangement, setArrangement] = useState<api.PayArrangement | "">(current?.fields.pay_arrangement ?? "");
  const [job, setJob] = useState("");
  const jobs = useMoneyRead("contract-jobs", api.listJobs, !contract);
  const [review, setReview] = useState<api.ContractFields>();
  const task = useMoneyTask();
  const keyFor = useCreateKey();
  function prepare() {
    const rate = fields.rate_pkr?.trim() ? decimal(fields.rate_pkr) : undefined;
    const hours = fields.hours_per_day?.trim() ? decimal(fields.hours_per_day, 0.01, 24) : undefined;
    const days = fields.days_per_week?.trim() ? Number(dateValue(fields.days_per_week)) : undefined;
    const date = fields.start_date?.trim() ? dateValue(fields.start_date) : undefined;
    const required = [fields.worker_name, fields.employer_name, fields.job_title, fields.work_location, fields.payment_schedule, date, rate, arrangement];
    const lines = (value?: string) => (value ?? "").split("\n").map((item) => item.trim()).filter(Boolean);
    const duties = lines(fields.duties);
    const additional = lines(fields.additional_terms);
    if (rate === null || hours === null || (days !== undefined && (!Number.isInteger(days) || days < 1 || days > 7))
      || (date && !validDate(date)) || duties.length > 20 || additional.length > 20
      || (contract && required.some((value) => typeof value !== "string" || !value.trim()))) {
      return task.fail("Check the values and try again.");
    }
    const text = (key: ContractFieldKey) => fields[key]?.trim() || (contract ? null : undefined);
    setReview({
      worker_name: text("worker_name"), employer_name: text("employer_name"), employer_address: text("employer_address"),
      job_title: text("job_title"), occupation: text("occupation"), work_location: text("work_location"),
      rate_pkr: rate ?? undefined, pay_arrangement: arrangement || undefined, payment_schedule: text("payment_schedule"),
      start_date: date, hours_per_day: hours ?? (contract ? null : undefined), days_per_week: days ?? (contract ? null : undefined),
      duties: duties.length || contract ? duties : undefined, leave_terms: text("leave_terms"),
      additional_terms: additional.length || contract ? additional : undefined,
    });
  }
  function save() {
    if (!review) return;
    const key = contract ? "" : keyFor({ review, docLanguage, job });
    void task.run(async (signal) => {
      const saved = contract ? await api.editContract(contract, review, docLanguage, signal)
        : await api.generateContract(review, docLanguage, job || undefined, key, signal);
      if (!signal.aborted) onSaved(saved);
    }, contract ? undefined : { retry: false, ambiguous: "Check the saved list before starting another draft." });
  }
  return <>
    <MoneyText style={q.inputLabel}>Unsigned draft</MoneyText>
    {language === "pa" && <MoneyText>Contract documents are available in Urdu and English. Punjabi explanations are available.</MoneyText>}
    {review ? <>
      <MoneyText>Review these details before saving.</MoneyText>
      <Details values={[
        ["Document language", t(docLanguage === "ur" ? "Urdu" : "English")],
        ["Wage period", arrangement ? t(optionLabel(arrangements, arrangement)!) : null],
        ...contractFields.map(([key, label]) => [label, fields[key]] as const),
      ]} />
      <MoneyButton label="Confirm" onPress={save} disabled={task.busy || task.conflict || task.error === "Check the saved list before starting another draft."} />
      <MoneyButton label="Edit contract" light onPress={() => { task.clear(); setReview(undefined); }} disabled={task.busy || task.conflict || task.error === "Check the saved list before starting another draft."} />
    </> : <>
      {!contract && <MoneyRead state={jobs}>{(data) => data.length > 0 && <JobChoices jobs={data} value={job} onChange={setJob} />}</MoneyRead>}
      <Choices label="Document language" options={[["ur", "Urdu"], ["en", "English"]]} value={docLanguage} onChange={setDocLanguage} />
      <Choices label="Wage period" options={[["", "None selected"], ...arrangements]} value={arrangement} onChange={setArrangement} />
      {contractFields.map(([key, label, maxLength, ltr]) => <Field key={key} label={label} maxLength={maxLength} ltr={!!ltr}
        multiline={key === "duties" || key === "additional_terms" || key === "leave_terms"}
        value={fields[key] ?? ""} onChange={(value) => setFields((previous) => ({ ...previous, [key]: value }))} />)}
      <MoneyButton label="Review" onPress={prepare} disabled={jobs.loading || !!jobs.error} />
    </>}
    <MoneyButton label="Cancel" light onPress={back} disabled={task.busy} />
    <TaskState task={task} reload={reload} />
  </>;
}

export const employmentTypes = [
  ["daily_wage", "Daily wage"], ["weekly_wage", "Weekly wage"], ["monthly_salary", "Monthly salary"],
  ["contract", "Contract work"], ["piece_rate", "Piece rate"], ["domestic_work", "Domestic work"],
] as const;
const wagePeriods = [["daily", "Daily"], ["weekly", "Weekly"], ["monthly", "Monthly"]] as const;
const schedules = [...wagePeriods, ["fortnightly", "Fortnightly"]] as const;

function ProfilePanel({ openPrivacy }: { openPrivacy: () => void }) {
  const read = useMoneyRead("profile", api.optionalProfile);
  const jobs = useMoneyRead("jobs", api.listJobs);
  const [mode, setMode] = useState<{ kind: "job" | "terms"; job?: api.Job }>();
  const { t, language } = useMoneyCopy();
  if (mode?.kind === "job") return <JobEditor job={mode.job} onSaved={() => { setMode(undefined); jobs.reload(); read.reload(); api.refreshMoney("employment"); }}
    reload={mode.job ? () => { setMode(undefined); jobs.reload(); } : undefined} cancel={() => setMode(undefined)} />;
  if (mode?.kind === "terms" && mode.job) return <TermsPanel job={mode.job} back={() => setMode(undefined)} />;
  return <>
    <MoneyRead state={read}>{(profile) => <NameEditor key={profile?.version ?? "new"} profile={profile} reload={read.reload} />}</MoneyRead>
    <MoneyButton label="Privacy & Quiet Mode" light onPress={openPrivacy} />
    <MoneyText style={q.title}>Employment</MoneyText>
    <MoneyRead state={jobs}>{(rows) => <>
      {rows.length === 0 && <MoneyText>No jobs saved.</MoneyText>}
      {rows.map((job) => <View key={job.employment_id} style={q.moneyDetail}>
        <MoneyText style={q.inputLabel} translateContent={false}>{occupationLabel(job.occupation ?? "", language) || t("Job")}</MoneyText>
        <Details values={[
          ["District", job.district && placeLabel(job.district, language)], ["Hours worked", job.hours_per_day],
          ["Amount (PKR)", job.wage_amount_pkr == null ? null : pkr(job.wage_amount_pkr, language)],
        ]} />
        <MoneyButton label="Edit job" light onPress={() => setMode({ kind: "job", job })} />
        <MoneyButton label="Wage agreements" light onPress={() => setMode({ kind: "terms", job })} />
      </View>)}
      <MoneyButton label="Add job" onPress={() => setMode({ kind: "job" })} />
    </>}</MoneyRead>
  </>;
}

function NameEditor({ profile, reload }: { profile: api.Profile | null; reload: () => void }) {
  const [name, setName] = useState(profile?.display_name ?? "");
  const [review, setReview] = useState(false);
  const [saved, setSaved] = useState(false);
  const [version, setVersion] = useState(profile?.version);
  const task = useMoneyTask();
  function save() {
    void task.run(async (signal) => {
      const result = await api.saveProfile(name.trim() || null, version, signal);
      if (!signal.aborted) {
        setVersion(result.version);
        setName(result.display_name ?? "");
        setReview(false);
        setSaved(true);
        api.refreshMoney("profile");
      }
    });
  }
  return <>
    {review ? <>
      <MoneyText>Review these details before saving.</MoneyText>
      <Details values={[["Display name", name.trim()]]} />
      <MoneyButton label="Confirm" onPress={save} disabled={task.busy || task.conflict} />
      <MoneyButton label="Cancel" light onPress={() => { setReview(false); task.clear(); }} disabled={task.busy} />
    </> : <>
      {!profile && !saved && <MoneyText>No profile saved.</MoneyText>}
      <Field label="Display name" value={name} onChange={(value) => { setName(value); setSaved(false); }} maxLength={80} />
      <MoneyButton label="Review" onPress={() => { task.clear(); setReview(true); }} />
      {saved && <MoneyText accessibilityLiveRegion="polite">Saved.</MoneyText>}
    </>}
    <TaskState task={task} reload={reload} />
  </>;
}

const jobFields = [
  ["occupation", "Occupation", 80], ["employer_name", "Employer", 120], ["district", "District", 60],
  ["start_date", "Start date", 10, true], ["wage_amount_pkr", "Amount (PKR)", 14, true],
  ["hours_per_day", "Standard hours per day", 5, true],
] as const;
type JobField = typeof jobFields[number][0];

function JobEditor({ job, onSaved, reload, cancel }: {
  job?: api.Job; onSaved: () => void; reload?: () => void; cancel: () => void;
}) {
  const { t } = useMoneyCopy();
  const [values, setValues] = useState<api.EmploymentFields>({ ...Object.fromEntries(jobFields.map(([key]) => [key, job?.[key] ?? ""])),
    employment_type: job?.employment_type ?? null, province: job?.province ?? null, wage_period: job?.wage_period ?? null, payment_schedule: job?.payment_schedule ?? null });
  const [review, setReview] = useState<api.EmploymentFields>();
  const task = useMoneyTask();
  const keyFor = useCreateKey();
  function set<K extends keyof api.EmploymentFields>(key: K, value: api.EmploymentFields[K]) {
    setValues((previous) => ({ ...previous, [key]: value }));
  }
  function prepare() {
    const text = (key: JobField) => values[key]?.trim() || null;
    const rate = text("wage_amount_pkr");
    const hours = text("hours_per_day");
    const date = dateValue(text("start_date") ?? "");
    const salary = rate ? decimal(rate) : null;
    const dailyHours = hours ? decimal(hours, 0.01, 24) : null;
    const occupation = text("occupation");
    const district = text("district");
    if ((occupation && occupation.length < 2) || (district && district.length < 2)
      || (rate && !salary) || (hours && !dailyHours) || (date && !validDate(date))) return task.fail("Check the values and try again.");
    task.clear();
    setReview({ ...values, occupation, district, employer_name: text("employer_name"),
      start_date: date || null, wage_amount_pkr: salary, hours_per_day: dailyHours });
  }
  function save() {
    if (!review) return;
    const key = job ? "" : keyFor(review);
    void task.run(async (signal) => {
      if (job) await api.editJob(job, review, signal);
      else await api.createJob(review, key, signal);
      if (!signal.aborted) onSaved();
    }, job ? undefined : { retry: false, ambiguous: "Check the saved list before starting another draft." });
  }
  const blocked = task.busy || task.conflict || task.error === "Check the saved list before starting another draft.";
  return <>
    <MoneyText style={q.title}>{job ? "Edit job" : "Add job"}</MoneyText>
    {review ? <>
      <MoneyText>Review these details before saving.</MoneyText>
      <Details values={[
        ...jobFields.map(([key, label]) => [label, review[key]] as const),
        ["Province", review.province && t(jurisdictionLabel(review.province))],
        ["Wage period", review.wage_period && t(optionLabel(wagePeriods, review.wage_period)!)],
        ["Employment type", review.employment_type && t(optionLabel(employmentTypes, review.employment_type)!)],
        ["Payment schedule", review.payment_schedule && t(optionLabel(schedules, review.payment_schedule)!)],
      ]} />
      <MoneyButton label="Confirm" onPress={save} disabled={blocked} />
      <MoneyButton label="Edit job" light onPress={() => { setReview(undefined); task.clear(); }} disabled={blocked} />
    </> : <>
      {jobFields.map(([key, label, maxLength, ltr]) => <Field key={key} label={label} value={values[key] ?? ""} onChange={(value) => set(key, value)} maxLength={maxLength} ltr={!!ltr} />)}
      <Choices label="Province" options={[["", "None selected"], ...provinces]} value={values.province ?? ""} onChange={(value) => set("province", value || null)} />
      <Choices label="Employment type" options={[["", "None selected"], ...employmentTypes]} value={values.employment_type ?? ""} onChange={(value) => set("employment_type", value || null)} />
      <Choices label="Wage period" options={[["", "None selected"], ...wagePeriods]} value={values.wage_period ?? ""} onChange={(value) => set("wage_period", value || null)} />
      <Choices label="Payment schedule" options={[["", "None selected"], ...schedules]} value={values.payment_schedule ?? ""} onChange={(value) => set("payment_schedule", value || null)} />
      <MoneyButton label="Review" onPress={prepare} />
    </>}
    <MoneyButton label="Cancel" light onPress={cancel} disabled={task.busy} />
    <TaskState task={task} reload={reload} />
  </>;
}

function TermsPanel({ job, back }: { job: api.Job; back: () => void }) {
  const { language, t } = useMoneyCopy();
  const list = useMoneyRead(job.employment_id, (signal) => api.listTerms(job.employment_id, signal));
  const [editing, setEditing] = useState(false);
  if (editing) return <TermsEditor job={job} back={() => setEditing(false)} saved={() => { setEditing(false); list.reload(); api.refreshMoney("employment"); }} />;
  return <>
    <MoneyText style={q.title}>Wage agreements</MoneyText>
    <MoneyRead state={list}>{(terms) => terms.length ? terms.map((row) => <View key={row.terms_id} style={q.moneyDetail}>
      <Details values={[
        ["Effective from", row.effective_from], ["Effective until", row.effective_to],
        ["Wage period", t(optionLabel(arrangements, row.arrangement) ?? "Wage period")], ["Amount (PKR)", pkr(row.rate_pkr, language)],
        ["Standard hours per day", row.standard_hours_per_day], ["Overtime multiplier", row.overtime_multiplier],
        ["Working days per month", row.working_days_per_month], ["Working days per week", row.working_days_per_week],
      ]} />
    </View>) : <MoneyText>No wage agreements saved.</MoneyText>}</MoneyRead>
    <MoneyButton label="Add wage agreement" onPress={() => setEditing(true)} />
    <MoneyButton label="Cancel" light onPress={back} />
  </>;
}

function TermsEditor({ job, back, saved }: { job: api.Job; back: () => void; saved: () => void }) {
  const { t } = useMoneyCopy();
  const [date, setDate] = useState(pakistanToday());
  const [arrangement, setArrangement] = useState<api.PayArrangement>(job.wage_period ?? "daily");
  const [rate, setRate] = useState(job.wage_amount_pkr ?? "");
  const [hours, setHours] = useState(job.hours_per_day ?? "");
  const [multiplier, setMultiplier] = useState("");
  const [days, setDays] = useState("");
  const [review, setReview] = useState<api.TermsDraft>();
  const task = useMoneyTask();
  const keyFor = useCreateKey();
  const periodLabel = arrangement === "monthly" ? "Working days per month" : "Working days per week";
  function prepare() {
    const amount = decimal(rate);
    const standard = hours.trim() ? decimal(hours, 0.01, 24) : undefined;
    const overtime = multiplier.trim() ? decimal(multiplier, 1, 5) : undefined;
    const effective = dateValue(date);
    const divisor = days.trim() ? Number(dateValue(days)) : undefined;
    if (!validDate(effective) || !amount || standard === null || overtime === null
      || (divisor !== undefined && (!Number.isInteger(divisor) || divisor < 1 || divisor > (arrangement === "monthly" ? 31 : 7)))) {
      return task.fail("Check the values and try again.");
    }
    task.clear();
    setReview({ effective_from: effective, arrangement, rate_pkr: amount,
      standard_hours_per_day: standard, overtime_multiplier: overtime,
      working_days_per_month: arrangement === "monthly" ? divisor : undefined,
      working_days_per_week: arrangement === "weekly" ? divisor : undefined });
  }
  return <>
    {review ? <>
      <MoneyText>Review these details before saving.</MoneyText>
      <Details values={[
        ["Effective from", review.effective_from], ["Wage period", t(optionLabel(arrangements, review.arrangement)!)], ["Amount (PKR)", review.rate_pkr],
        ["Standard hours per day", review.standard_hours_per_day], ["Overtime multiplier", review.overtime_multiplier],
        ["Working days per month", review.working_days_per_month], ["Working days per week", review.working_days_per_week],
      ]} />
      <MoneyButton label="Confirm" disabled={task.busy || task.conflict} onPress={() => {
        const key = keyFor(review);
        void task.run(async (signal) => {
          await api.addTerms(job.employment_id, review, key, signal);
          if (!signal.aborted) saved();
        });
      }} />
      <MoneyButton label="Edit Record" light disabled={task.busy} onPress={() => { task.clear(); setReview(undefined); }} />
    </> : <>
      <Field label="Effective from" value={date} onChange={setDate} ltr maxLength={10} />
      <Choices label="Wage period" options={arrangements} value={arrangement} onChange={(value) => { setArrangement(value); setDays(""); }} />
      <Field label="Amount (PKR)" value={rate} onChange={setRate} ltr />
      <Field label="Standard hours per day" value={hours} onChange={setHours} ltr />
      <Field label="Overtime multiplier" value={multiplier} onChange={setMultiplier} ltr />
      {(arrangement === "monthly" || arrangement === "weekly") && <Field label={periodLabel} value={days} onChange={setDays} ltr maxLength={2} />}
      <MoneyButton label="Review" onPress={prepare} />
    </>}
    <MoneyButton label="Cancel" light onPress={back} disabled={task.busy} />
    <TaskState task={task} />
  </>;
}

type PreferenceSection = "language" | "voices" | "greetings" | "accessibility";
function PreferencesPanel({ section }: { section: PreferenceSection }) {
  const { preferenceValue, serverPreferences } = useWorkspace();
  const preferences = useMoneyRead("preferences", api.preferences, section === "accessibility");
  const voice = useMoneyRead("voice", api.voicePreferences, section === "voices" || section === "greetings");
  if (section === "language") {
    if (preferenceValue) return <PreferencesEditor section={section} initial={preferenceValue} />;
    return <MoneyRead state={{
      data: serverPreferences.data,
      error: serverPreferences.error,
      loading: serverPreferences.state === "loading",
      reload: serverPreferences.refresh,
    }}>{(data) => <PreferencesEditor section={section} initial={data.preferences} />}</MoneyRead>;
  }
  return section === "voices" || section === "greetings"
    ? <MoneyRead state={voice}>{(data) => <PreferencesEditor section={section} initial={data.preferences} voice={data} />}</MoneyRead>
    : <MoneyRead state={preferences}>{(data) => <PreferencesEditor section={section} initial={data.preferences} />}</MoneyRead>;
}

function useApplyPreferences() {
  return (saved: api.Preferences) => {
    if (saved.quiet_mode) void Speech.stop().catch(() => undefined);
    api.refreshMoney("preferences");
  };
}

function PreferencesEditor({ section, initial, voice }: { section: PreferenceSection; initial: api.Preferences; voice?: api.VoicePreferences }) {
  const { locale } = useLocale();
  const { savePreferences } = useWorkspace();
  const apply = useApplyPreferences();
  const [draft, setDraft] = useState(initial);
  const [extras, setExtras] = useState<api.VoiceOptions>({
    spoken_greeting_opt_in: voice?.spoken_greeting_opt_in ?? false,
    autoplay: voice?.autoplay ?? false,
    speaking_rate: voice?.speaking_rate ?? 1,
  });
  const [rate, setRate] = useState(String(extras.speaking_rate));
  const [timeout, setTimeoutSeconds] = useState(String(initial.listening_timeout_seconds));
  const [personaName, setPersonaName] = useState(voice?.active_voice.name);
  const [saved, setSaved] = useState(false);
  const task = useMoneyTask();
  useEffect(() => {
    if (section === "language") setDraft((previous) => ({ ...previous, language: locale }));
  }, [locale, section]);
  const set = <K extends keyof api.Preferences>(key: K, value: api.Preferences[K]) => {
    task.clear();
    setSaved(false);
    setDraft((previous) => ({ ...previous, [key]: value }));
  };
  const setExtra = <K extends keyof api.VoiceOptions>(key: K, value: api.VoiceOptions[K]) => {
    task.clear();
    setSaved(false);
    setExtras((previous) => ({ ...previous, [key]: value }));
  };
  function save() {
    const speed = decimal(rate, 0.75, 1.25);
    const seconds = Number(dateValue(timeout));
    if (section === "voices" && (!speed || !Number.isInteger(seconds) || seconds < 3 || seconds > 30)) return task.fail("Check the values and try again.");
    void task.run(async (signal) => {
      let result: api.Preferences;
      if (section === "voices" || section === "greetings") {
        const response = await api.saveVoicePreferences(section === "voices"
          ? { assistant_voice: "male", autoplay: extras.autoplay, speaking_rate: Number(speed), voice_first: draft.voice_first, listening_timeout_seconds: seconds }
          : { auto_greeting: extras.spoken_greeting_opt_in, greeting_frequency: draft.greeting_frequency, spoken_greeting_opt_in: extras.spoken_greeting_opt_in },
        signal);
        if (signal.aborted) return;
        result = response.preferences;
        setExtras({ spoken_greeting_opt_in: response.spoken_greeting_opt_in, autoplay: response.autoplay, speaking_rate: response.speaking_rate });
        setRate(String(response.speaking_rate));
        setPersonaName(response.active_voice.name);
        setTimeoutSeconds(String(result.listening_timeout_seconds));
      } else if (section === "language") {
        const savedPreferences = await savePreferences({ language: draft.language, script: "native" });
        if (signal.aborted) return;
        if (!savedPreferences) {
          task.fail("The change could not be verified. Try the action again.");
          return;
        }
        result = savedPreferences;
      } else {
        const response = await api.savePreferences({ text_size: draft.text_size, accessibility_mode: draft.accessibility_mode }, signal);
        if (signal.aborted) return;
        result = response.preferences;
      }
      setDraft(result);
      setSaved(true);
      if (section !== "language") apply(result);
    });
  }
  return <>
    {section === "language" && <Choices label="Language" options={languages} value={draft.language} onChange={(value) => set("language", value)} />}
    {section === "accessibility" && <>
      <Choices label="Text size" options={[["normal", "Normal"], ["large", "Large"], ["extra_large", "Extra large"]]}
        value={draft.text_size} onChange={(value) => set("text_size", value)} />
      <Choices label="Accessibility mode" options={[["standard", "Standard"], ["low_literacy", "Simple reading"], ["screen_reader", "Screen reader"]]}
        value={draft.accessibility_mode} onChange={(value) => set("accessibility_mode", value)} />
    </>}
    {section === "voices" && <>
      <MoneyText translateContent={false}>{personaName}</MoneyText>
      <Field label="Speaking rate" value={rate} onChange={(value) => { setSaved(false); setRate(value); }} ltr />
      <Field label="Listening timeout (seconds)" value={timeout} onChange={(value) => { setSaved(false); setTimeoutSeconds(value); }} ltr />
      <Toggle label="Autoplay" value={extras.autoplay} onChange={(value) => setExtra("autoplay", value)} />
      <Toggle label="Voice-first controls" value={draft.voice_first} onChange={(value) => set("voice_first", value)} />
    </>}
    {section === "greetings" && <>
      <Toggle label="Spoken greeting consent" value={extras.spoken_greeting_opt_in} onChange={(value) => setExtra("spoken_greeting_opt_in", value)} />
      <Choices label="Greeting frequency" options={[["every_open", "Every open"], ["once_per_day", "Once per day"], ["off", "Off"]]}
        value={draft.greeting_frequency} onChange={(value) => set("greeting_frequency", value)} />
    </>}
    <MoneyButton label="Confirm" onPress={save} disabled={task.busy} />
    {saved && <MoneyText accessibilityLiveRegion="polite">Saved.</MoneyText>}
    <TaskState task={task} />
  </>;
}

const consentNames: Record<api.Consent, string> = {
  store_profile_details: "Allow storage of profile details", store_employment_details: "Allow storage of employment details",
  store_wage_records: "Allow storage of wage records and receipts", store_conversation_history: "Allow storage of conversation history",
};

function PrivacyPanel() {
  const preferences = useMoneyRead("privacy-preferences", api.preferences);
  const profile = useMoneyRead("privacy-profile", api.optionalProfile);
  return <>
    <MoneyRead state={preferences}>{(data) => <QuietEditor initial={data.preferences.quiet_mode} />}</MoneyRead>
    <MoneyRead state={profile}>{(data) => <ConsentEditor initial={data?.consents ?? {}} />}</MoneyRead>
  </>;
}

function QuietEditor({ initial }: { initial: boolean }) {
  const [quiet, setQuiet] = useState(initial);
  const [saved, setSaved] = useState(false);
  const apply = useApplyPreferences();
  const task = useMoneyTask();
  return <>
    <Toggle label="Quiet mode" value={quiet} onChange={(value) => { task.clear(); setQuiet(value); setSaved(false); }} />
    <MoneyButton label="Save quiet mode" onPress={() => void task.run(async (signal) => {
      const result = await api.savePreferences({ quiet_mode: quiet }, signal);
      if (!signal.aborted) { setQuiet(result.preferences.quiet_mode); setSaved(true); apply(result.preferences); }
    })} disabled={task.busy} />
    {saved && <MoneyText accessibilityLiveRegion="polite">Saved.</MoneyText>}
    <TaskState task={task} />
  </>;
}

function ConsentEditor({ initial }: { initial: api.Profile["consents"] }) {
  const [stored, setStored] = useState(initial);
  const [draft, setDraft] = useState(initial);
  const [saved, setSaved] = useState(false);
  const task = useMoneyTask();
  const keys = Object.keys(consentNames) as api.Consent[];
  const changed = keys.filter((key) => !!draft[key] !== !!stored[key]);
  return <>
    {keys.map((key) => <Toggle key={key} label={consentNames[key]} value={draft[key] === true}
      onChange={(value) => { task.clear(); setDraft((previous) => ({ ...previous, [key]: value })); setSaved(false); }} />)}
    <MoneyButton label="Save consent choices" disabled={task.busy || !changed.length} onPress={() => {
      const body = Object.fromEntries(changed.map((key) => [key, draft[key] === true]));
      void task.run(async (signal) => {
        const result = await api.saveConsents(body, signal);
        if (!signal.aborted) { setStored(result.consents); setDraft(result.consents); setSaved(true); api.refreshMoney("profile"); }
      });
    }} />
    {saved && <MoneyText accessibilityLiveRegion="polite">Saved.</MoneyText>}
    <TaskState task={task} />
  </>;
}

function TourPanel({ onDone }: { onDone: () => void }) {
  const backend = useMoneyRead("tour", api.tour);
  const [override, setOverride] = useState<api.Tour>();
  const task = useMoneyTask();
  return <MoneyRead state={backend}>{(initial) => {
    const tour = override ?? initial;
    const step = tour.steps.find(({ index }) => index === tour.current_index);
    const running = tour.state === "playing" || tour.state === "paused";
    const progress = (action: api.TourAction, index?: number) => void task.run(async (signal) => {
      const result = await api.tourProgress(action, index, signal);
      if (signal.aborted) return;
      if (result.state === "completed" || result.state === "skipped") onDone();
      else setOverride(result);
    }, { retry: false, ambiguous: "Reload latest" });
    return <>
      {running && step && <>
        <MoneyText style={q.title} translateContent={false}>{step.title}</MoneyText>
        <MoneyText style={q.body} translateContent={false}>{step.text}</MoneyText>
      </>}
      {!running && <MoneyButton label="Start tour" onPress={() => progress("replay", 0)} disabled={task.busy} />}
      {running && <>
        {tour.current_index > 0 && <MoneyButton label="Previous" light onPress={() => progress("previous")} disabled={task.busy} />}
        {tour.current_index < tour.steps.length - 1
          ? <MoneyButton label="Next" onPress={() => progress("next")} disabled={task.busy} />
          : <MoneyButton label="Finish tour" onPress={() => progress("complete")} disabled={task.busy} />}
        <MoneyButton label="Skip tour" light onPress={() => progress("skip")} disabled={task.busy} />
      </>}
      <TaskState task={task} />
      {task.error && <MoneyButton label="Reload latest" light onPress={() => { task.clear(); setOverride(undefined); backend.reload(); }} />}
    </>;
  }}</MoneyRead>;
}

function ExportPanel() {
  const task = useMoneyTask();
  const exportData = (zip: boolean) => void task.run(async (signal) => {
    if (zip) {
      const file = await api.exportZip(signal);
      await downloadPrivate(file, "haqmera-account.zip", ["application/zip"], signal);
    } else {
      const data = await api.exportJson(signal);
      if (!signal.aborted) {
        const file = new Response(JSON.stringify(data, null, 2), { headers: { "Content-Type": "application/json" } });
        await downloadPrivate(file, "haqmera-account.json", ["application/json"], signal);
      }
    }
  });
  return <>
    <MoneyButton label="Download JSON" onPress={() => exportData(false)} disabled={task.busy} />
    <MoneyButton label="Download ZIP with files" light onPress={() => exportData(true)} disabled={task.busy} />
    <TaskState task={task} cancel />
  </>;
}

function AccountPanel({ deletion, openExport, onClose, onBusy }: { deletion?: boolean; openExport?: () => void; onClose: () => void; onBusy?: (busy: boolean) => void }) {
  const { logout } = useAuth();
  const { t } = useMoneyCopy();
  const [phrase, setPhrase] = useState("");
  const task = useMoneyTask();
  useEffect(() => { onBusy?.(task.busy); }, [task.busy, onBusy]);
  function signOut() {
    void Speech.stop().catch(() => undefined);
    onClose();
    logout();
  }
  function remove() {
    if (phrase !== api.accountPhrase) return;
    void task.run(async (signal) => {
      const result = await api.deleteAccount(phrase, signal);
      if (signal.aborted) return;
      const message = t(result.auth_account_deleted ? "Account and data deleted." : "Saved data deleted. The sign-in account may remain.");
      signOut();
      if (Platform.OS === "web") window.alert(message);
      else Alert.alert(message);
    }, { ambiguous: "Deletion could not be verified. Some saved data may already be gone." });
  }
  return deletion ? <>
    <MoneyText>This permanently deletes your saved account data and files.</MoneyText>
    <MoneyButton label="Export My Data" light onPress={() => openExport?.()} disabled={task.busy} />
    <MoneyText>Type DELETE MY ACCOUNT to confirm.</MoneyText>
    <Field label="Confirmation phrase" ltr value={phrase} onChange={(value) => { task.clear(); setPhrase(value); }} maxLength={40} />
    <MoneyButton label="Delete account permanently" danger onPress={remove} disabled={phrase !== api.accountPhrase || task.busy} />
    <TaskState task={task} />
  </> : <>
    <MoneyButton label="Log Out" danger onPress={signOut} disabled={task.busy} />
    <MoneyButton label="Sign out everywhere" light disabled={task.busy} onPress={() => void task.run(async (signal) => {
      const result = await api.logoutAll(signal);
      if (!result.revoked) throw new Error("SIGN_OUT_UNAVAILABLE");
      if (!signal.aborted) signOut();
    })} />
    <TaskState task={task} />
  </>;
}
