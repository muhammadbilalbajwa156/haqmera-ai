import React from "react";
import {
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextProps,
  View,
  ViewStyle,
  StyleProp,
} from "react-native";
import MaterialCommunityIcons from "@expo/vector-icons/MaterialCommunityIcons";
import {
  ArrowLeft,
  ArrowRight,
  Bell,
  BriefcaseBusiness,
  Calendar,
  CalendarDays,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Coins,
  FileText,
  Folder,
  MapPin,
  MapPinned,
  PencilLine,
  ReceiptText,
  Scale,
  UserRound,
  Volume2,
  Mic,
  MicOff,
  Phone,
  MessageSquare,
  FileUp,
  RotateCw,
  Hand,
  MoreHorizontal,
  Play,
  UserPlus,
  Check,
  ShieldCheck,
  HardHat,
  type LucideIcon,
} from "lucide-react-native";
import { localeTag, translate, useLocale } from "./locale";
import { useWorkspace } from "./workspace";
const ink = "#032d1d";
function contrastColor(color: string) {
  if (
    color === "white" ||
    color === "#fff" ||
    /^#f[0-9a-f]f[0-9a-f]f[0-9a-f]$/i.test(color)
  )
    return {};
  if (/^#(?:ff|ce|bf|bd|c5|ed)/i.test(color)) return { color: "#9d2019" };
  return { color: "#00190e" };
}
export type IconName = React.ComponentProps<
  typeof MaterialCommunityIcons
>["name"];
// Inter supplies Latin letters and digits while Naskh shapes Arabic-script runs.
export function arabicFont(latin = "Inter_400Regular") {
  return Platform.OS === "web" ? `${latin}, NotoNaskhArabic, sans-serif` : "NotoNaskhArabic";
}

export function Label({
  style,
  children,
  translateContent = true,
  ...props
}: TextProps & { translateContent?: boolean }) {
  const { locale } = useLocale();
  const { preferences } = useWorkspace();
  const parts = React.Children.toArray(children);
  const localized = !translateContent
    ? children
    : parts.every(
          (child) => typeof child === "string" || typeof child === "number",
        )
      ? translate(parts.join(""), locale)
      : React.Children.map(children, (child) =>
          typeof child === "string" ? translate(child, locale) : child,
        );
  const hasArabic = React.Children.toArray(localized).some(
    (child) => typeof child === "string" && /[\u0600-\u06ff]/.test(child),
  );
  const flat = StyleSheet.flatten(style) || {};
  const isBold = /Bold|SemiBold/.test(String(flat.fontFamily));
  const language = props.accessibilityLanguage ?? localeTag(locale);
  return (
    <Text
      {...props}
      accessibilityLanguage={language}
      {...(Platform.OS === "web" ? { lang: language } : {})}
      style={[
        {
          fontFamily: "Inter_400Regular",
          color: ink,
          includeFontPadding: false,
        },
        style,
        preferences.contrast && contrastColor(String(flat.color || ink)),
        hasArabic && {
          fontFamily: arabicFont(isBold ? "Inter_700Bold" : "Inter_400Regular"),
          fontWeight: isBold ? "700" : "500",
          letterSpacing: 0,
          writingDirection: flat.writingDirection || "rtl",
          textAlign: flat.textAlign || "right",
          lineHeight: Number(flat.fontSize || 14) * 1.43,
        },
      ]}
    >
      {localized}
    </Text>
  );
}
const lineIcons: Partial<Record<IconName, LucideIcon>> = {
  "hard-hat": HardHat,
  microphone: Mic,
  "microphone-off": MicOff,
  phone: Phone,
  "message-text-outline": MessageSquare,
  "file-upload-outline": FileUp,
  refresh: RotateCw,
  "hand-back-right-outline": Hand,
  "dots-horizontal": MoreHorizontal,
  play: Play,
  "account-plus": UserPlus,
  check: Check,
  "shield-check": ShieldCheck,
  "arrow-left": ArrowLeft,
  "arrow-right": ArrowRight,
  "account-outline": UserRound,
  "briefcase-outline": BriefcaseBusiness,
  "map-marker-outline": MapPin,
  "database-outline": Coins,
  "clock-outline": Clock3,
  "calendar-month-outline": CalendarDays,
  "pencil-outline": PencilLine,
  "chevron-left": ChevronLeft,
  "chevron-right": ChevronRight,
  "chevron-down": ChevronDown,
  "bell-outline": Bell,
  "receipt-text-outline": ReceiptText,
  "calendar-blank-outline": Calendar,
  "scale-balance": Scale,
  "file-document-outline": FileText,
  "folder-outline": Folder,
  "volume-high": Volume2,
  "map-marker-path": MapPinned,
};
export function Icon({
  name,
  size = 22,
  color = ink,
}: {
  name: IconName;
  size?: number;
  color?: string;
}) {
  if (name === "waveform") {
    return (
      <View
        style={{
          height: size,
          flexDirection: "row",
          alignItems: "center",
          gap: 2,
        }}
      >
        {[4, 9, 15, 20, 13, 7, 4].map((height, i) => (
          <View
            key={i}
            style={{
              width: 1.5,
              height: (height * size) / 20,
              borderRadius: 2,
              backgroundColor: color,
            }}
          />
        ))}
      </View>
    );
  }
  const LineIcon = lineIcons[name];
  return LineIcon ? (
    <LineIcon
      size={size}
      color={color}
      strokeWidth={1.8}
      style={{ position: "relative", zIndex: 1 }}
    />
  ) : (
    <MaterialCommunityIcons
      name={name}
      size={size}
      color={color}
      style={{
        width: size,
        height: size,
        lineHeight: size,
        textAlign: "center",
        includeFontPadding: false,
      }}
    />
  );
}
export function Tap({
  label,
  onPress,
  style,
  children,
  selected,
  expanded,
}: {
  label: string;
  onPress: () => void;
  style?: StyleProp<ViewStyle>;
  children: React.ReactNode;
  selected?: boolean;
  expanded?: boolean;
}) {
  const { locale } = useLocale();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={translate(label, locale)}
      accessibilityState={{ selected, expanded }}
      aria-pressed={selected}
      aria-expanded={expanded}
      onPress={onPress}
      style={({ pressed }) => [style, pressed && { opacity: 0.75 }]}
    >
      {children}
    </Pressable>
  );
}
