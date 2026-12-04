import React, { useCallback, useEffect, useRef, useState } from "react";
import { StyleSheet, View } from "react-native";
import {
  getAlert,
  getAlerts,
  getNotifications,
  getReminders,
  readNotification,
  updateAlert,
  updateReminder,
  type Alert,
  type Notification,
} from "./api/shell";
import { formatDate, useLocale } from "./locale";
import {
  HeroFrame,
  ShellButton,
  ShellCard,
  ShellError,
  ShellTabs,
  ShellTitle,
} from "./screens";
import { Icon, Label, Tap, type IconName } from "./ui";
import { useRemote, useWorkspace } from "./workspace";

export type NotificationsProps = {
  height: number;
  onBack: () => void;
  onOpen: (screen: string, id?: string) => void;
  alertId?: string;
};
const reminderRoutes: Record<string, string> = {
  daily_record: "diary",
  missing_records: "diary",
  salary_upcoming: "diary",
  salary_overdue: "diary",
  payment_followup: "diary",
  weekly_summary: "diary",
  monthly_summary: "diary",
  complaint_incomplete: "complaints",
  evidence_missing: "complaints",
  approval_pending: "complaints",
  case_follow_up: "cases",
  documents_requested: "cases",
};

function NoticeRow({
  title,
  body,
  date,
  unread,
  icon,
  onPress,
}: {
  title: string;
  body?: string;
  date?: string;
  unread: boolean;
  icon: IconName;
  onPress: () => void;
}) {
  const { locale } = useLocale();
  const rtl = locale !== "en";
  return (
    <Tap label={title} onPress={onPress} style={[styles.row, rtl && { flexDirection: "row-reverse" }]}>
      <View style={[styles.rowIcon, unread && { backgroundColor: "#ffe7dc" }]}>
        <Icon name={icon} size={21} color={unread ? "#df5d23" : "#078122"} />
      </View>
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <Label numberOfLines={2} style={styles.rowTitle}>
          {title}
        </Label>
        {!!body && (
          <Label numberOfLines={2} style={styles.rowBody}>
            {body}
          </Label>
        )}
        {!!date && (
          <Label translateContent={false} style={styles.rowDate}>
            {date}
          </Label>
        )}
      </View>
      {unread && <View style={styles.unread} />}
      <Icon name={rtl ? "chevron-left" : "chevron-right"} size={18} />
    </Tap>
  );
}

export function NotificationsPage({
  height,
  onBack,
  onOpen,
  alertId,
}: NotificationsProps) {
  const { locale } = useLocale();
  const {
    preferenceValue,
    preferenceBusy,
    preferenceError,
    savePreferences,
    serverPreferences,
  } = useWorkspace();
  const [tab, setTab] = useState<"notifications" | "alerts" | "preferences">(
    alertId ? "alerts" : "notifications",
  );
  const [selectedAlert, selectAlert] = useState(alertId);
  const [noticeSelection, setNoticeSelection] = useState<{ locale: string; notice: Notification }>();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [pending, setPending] = useState(false);
  const [mutationError, setMutationError] = useState(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  const notices = useRemote(getNotifications, tab === "notifications", locale);
  const alerts = useRemote(getAlerts, tab === "alerts", locale);
  const reminders = useRemote(getReminders, tab === "preferences");
  const detail = useRemote(
    useCallback((signal: AbortSignal) => getAlert(selectedAlert!, signal), [selectedAlert]),
    !!selectedAlert,
    locale,
  );
  const selectedNotice = noticeSelection?.locale === locale
    ? noticeSelection.notice
    : notices.data?.find((item) => item.notification_id === noticeSelection?.notice.notification_id);
  function selectNotice(notice: Notification | undefined) {
    setNoticeSelection(notice ? { locale, notice } : undefined);
  }

  function changeTab(next: typeof tab) {
    setTab(next);
    selectAlert(undefined);
    selectNotice(undefined);
    setMutationError(false);
  }

  async function mutate(action: (signal: AbortSignal) => Promise<void>) {
    if (request.current) return;
    const active = new AbortController();
    request.current = active;
    setPending(true);
    setMutationError(false);
    try {
      await action(active.signal);
    } catch {
      if (!active.signal.aborted) setMutationError(true);
    } finally {
      request.current = null;
      if (!active.signal.aborted) setPending(false);
    }
  }

  function actOnAlert(alert: Alert, action: "read" | "dismiss") {
    void mutate(async (signal) => {
      await updateAlert(alert.alert_id, action, signal);
      if (signal.aborted) return;
      if (action === "dismiss") selectAlert(undefined);
      else detail.refresh();
      alerts.refresh();
    });
  }

  function markNotice(notice: Notification) {
    void mutate(async (signal) => {
      const updated = await readNotification(notice.notification_id, signal);
      if (signal.aborted) return;
      selectNotice(updated);
      notices.refresh();
    });
  }

  const rows = [
    ...new Map(
      notices.data?.map((notice) => [notice.delivery_key, notice]),
    ).values(),
  ].filter((notice) => !unreadOnly || !notice.read);
  const alertRows = [
    ...new Map(alerts.data?.map((alert) => [alert.alert_id, alert])).values(),
  ];
  const renderDate = (date: string) => formatDate(date, locale);
  const back = () => {
    if (selectedAlert || noticeSelection) {
      selectAlert(undefined);
      selectNotice(undefined);
      setMutationError(false);
    } else onBack();
  };
  const alert =
    detail.data?.alert_id === selectedAlert ? detail.data : undefined;

  return (
    <HeroFrame
      title="Notifications & Alerts"
      subtitle="Wage alerts, reminders and case updates in one place."
      icon="bell-outline"
      minHeight={height}
      onBack={pending ? () => undefined : back}
    >
      <ShellTabs
        tabs={[
          { value: "notifications", label: "Notifications", icon: "bell-outline" },
          { value: "alerts", label: "Alerts", icon: "alert-circle-outline" },
          { value: "preferences", label: "Preferences", icon: "tune-variant" },
        ]}
        value={tab}
        onChange={changeTab}
        disabled={pending}
      />
      {mutationError && (
        <ShellError label="The change could not be verified. Try the action again." />
      )}
      {selectedAlert ? (
        <ShellCard>
          {detail.state === "error" && <ShellError retry={detail.refresh} />}
          {detail.state !== "error" && !alert && (
            <Label accessibilityLiveRegion="polite">Loading…</Label>
          )}
          {alert && (
            <>
              <ShellTitle>{alert.title}</ShellTitle>
              <Label>{alert.message}</Label>
              {alert.status === "active" && (
                <ShellButton
                  label="Mark alert as read"
                  onPress={() => actOnAlert(alert, "read")}
                  disabled={pending}
                />
              )}
              {alert.status === "read" && <Label>Read</Label>}
              {(alert.status === "active" || alert.status === "read") && (
                <ShellButton
                  label="Dismiss alert"
                  onPress={() => actOnAlert(alert, "dismiss")}
                  disabled={pending}
                />
              )}
              {alert.actions.map((action) => {
                if (action.action === "open_diary")
                  return (
                    <ShellButton
                      key={action.action}
                      label={action.label}
                      onPress={() => onOpen("diary", alert.record_ids[0])}
                      disabled={pending}
                    />
                  );
                if (action.action === "dispute_help")
                  return (
                    <ShellButton
                      key={action.action}
                      label={action.label}
                      onPress={() => onOpen("complaints")}
                      disabled={pending}
                    />
                  );
                return null;
              })}
            </>
          )}
        </ShellCard>
      ) : noticeSelection && !selectedNotice && notices.state === "loading" ? (
        <Label accessibilityLiveRegion="polite">Loading…</Label>
      ) : selectedNotice ? (
        <ShellCard>
          <ShellTitle>{selectedNotice.title}</ShellTitle>
          <Label>{selectedNotice.body}</Label>
          {selectedNotice.read ? (
            <Label>Read</Label>
          ) : (
            <ShellButton
              label="Mark notification as read"
              onPress={() => markNotice(selectedNotice)}
              disabled={pending}
            />
          )}
          {selectedNotice.source === "alert" ? (
            <ShellButton
              label="Open alert"
              onPress={() => {
                setTab("alerts");
                selectNotice(undefined);
                selectAlert(selectedNotice.source_id);
              }}
              disabled={pending}
            />
          ) : (
            <ShellButton
              label="Open related screen"
              onPress={() => {
                const route =
                  reminderRoutes[selectedNotice.message_key] ?? "diary";
                onOpen(
                  route,
                  route === "cases"
                    ? selectedNotice.params?.case_id
                    : route === "complaints"
                    ? selectedNotice.params?.complaint_id
                    : undefined,
                );
              }}
              disabled={pending}
            />
          )}
        </ShellCard>
      ) : tab === "notifications" ? (
        <>
          <ShellButton
            label="Unread only"
            selected={unreadOnly}
            onPress={() => setUnreadOnly((value) => !value)}
          />
          {notices.state === "loading" && (
            <Label accessibilityLiveRegion="polite">Loading…</Label>
          )}
          {notices.state === "error" && <ShellError retry={notices.refresh} />}
          {notices.data && rows.length === 0 && (
            <Label>No notifications.</Label>
          )}
          {rows.length > 0 && (
            <ShellCard>
              {rows.map((notice) => (
                <NoticeRow
                  key={notice.notification_id}
                  title={notice.title}
                  body={notice.body}
                  date={renderDate(notice.created_at)}
                  unread={!notice.read}
                  icon={notice.source === "alert" ? "alert-circle-outline" : "bell-outline"}
                  onPress={() => selectNotice(notice)}
                />
              ))}
            </ShellCard>
          )}
        </>
      ) : tab === "alerts" ? (
        <>
          {alerts.state === "loading" && (
            <Label accessibilityLiveRegion="polite">Loading…</Label>
          )}
          {alerts.state === "error" && <ShellError retry={alerts.refresh} />}
          {alerts.data && alertRows.length === 0 && (
            <Label>No active or read alerts.</Label>
          )}
          {alertRows.length > 0 && (
            <ShellCard>
              {alertRows.map((item) => (
                <NoticeRow
                  key={item.alert_id}
                  title={item.title}
                  body={item.message}
                  date={renderDate(item.created_at)}
                  unread={item.status === "active"}
                  icon="alert-circle-outline"
                  onPress={() => selectAlert(item.alert_id)}
                />
              ))}
            </ShellCard>
          )}
        </>
      ) : (
        <>
          <ShellCard>
            <ShellTitle>Notification preferences</ShellTitle>
            {serverPreferences.state === "error" && (
              <ShellError retry={serverPreferences.refresh} />
            )}
            {preferenceError && (
              <ShellError label="The change could not be verified. Try the action again." />
            )}
            {serverPreferences.state === "loading" && (
              <Label accessibilityLiveRegion="polite">Loading…</Label>
            )}
            {preferenceValue && (
              <ShellButton
                label="Quiet mode"
                disabled={preferenceBusy}
                selected={preferenceValue.quiet_mode}
                onPress={() =>
                  void savePreferences({
                    quiet_mode: !preferenceValue.quiet_mode,
                  })
                }
              />
            )}
          </ShellCard>
          <ShellCard>
            <ShellTitle>Reminders</ShellTitle>
            {reminders.state === "loading" && (
              <Label accessibilityLiveRegion="polite">Loading…</Label>
            )}
            {reminders.state === "error" && (
              <ShellError retry={reminders.refresh} />
            )}
            {reminders.data?.length === 0 && (
              <Label>No reminders scheduled.</Label>
            )}
            {reminders.data?.map((item) => (
              <ShellButton
                key={item.reminder_id}
                label={item.kind}
                selected={item.enabled}
                disabled={pending}
                onPress={() =>
                  void mutate(async (signal) => {
                    await updateReminder(
                      item.reminder_id,
                      !item.enabled,
                      signal,
                    );
                    if (!signal.aborted) reminders.refresh();
                  })
                }
              />
            ))}
          </ShellCard>
        </>
      )}
    </HeroFrame>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 11, minHeight: 56, paddingVertical: 6 },
  rowIcon: {
    width: 38,
    height: 38,
    borderRadius: 11,
    backgroundColor: "#eaf3d3",
    alignItems: "center",
    justifyContent: "center",
  },
  rowTitle: { fontFamily: "Inter_700Bold", fontSize: 14, letterSpacing: -0.4 },
  rowBody: { fontSize: 12, color: "#5d665f", letterSpacing: -0.2 },
  rowDate: { fontSize: 10.5, color: "#868783" },
  unread: { width: 8, height: 8, borderRadius: 4, backgroundColor: "#ff623f" },
});
