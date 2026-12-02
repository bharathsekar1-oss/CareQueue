import i18n from "i18next";
import { initReactI18next } from "react-i18next";

const resources = {
  en: {
    translation: {
      appName: "CareQueue",
      tagline: "Chennai Waiting-Time Intelligence",
      emergencyBanner: "In an emergency call 108 (ambulance) or 112. CareQueue is not for emergencies and does not give medical advice.",
      pilotBanner: "Chennai Pilot — Directory data from © OpenStreetMap contributors. Live queues are active only at onboarded pilot hospitals.",
      landingHeadline: "Know your wait before you leave home.",
      landingSub: "Discover nearby hospitals and clinics across Chennai, check live queue positions at onboarded clinics, and plan your departure with transparent wait estimates.",
      findCareCta: "Find care near me",
      howItWorks: "How it works",
      nav: {
        findCare: "Find care",
        myVisits: "My visits",
        profile: "Profile",
        doctor: "Doctor",
        reception: "Reception",
        admin: "Admin",
        chennaiOps: "Chennai Ops",
        designSystem: "Design System",
        signIn: "Sign in",
        signOut: "Sign out",
      },
      location: {
        explainerTitle: "Find nearby care in Chennai",
        explainerBody: "We use your location once to sort hospitals by distance. We don't store or log your coordinates.",
        useMyLocation: "Use my location",
        orChooseArea: "Or pick a Chennai locality / pincode",
        searchPlaceholder: "Search address or landmark in Chennai (submit to search)",
        searchBtn: "Search",
        allLocalities: "All localities",
        allTypes: "All facilities",
        hospitalsOnly: "Hospitals",
        clinicsOnly: "Clinics",
        onboardedOnly: "Live queue active only",
        discoveredNotice: "Live queue not available at this hospital yet",
        callHospital: "Call",
        directions: "Directions",
        askToJoin: "Ask this hospital to join CareQueue",
        joinRequested: "Request recorded — thank you",
      },
      token: {
        yourToken: "Your Token",
        position: "Queue Position",
        ahead: "Patients Ahead",
        estimatedWait: "Estimated Wait",
        estimateOnly: "Estimate only — not a guarantee or clinical triage",
        lastUpdated: "Last updated",
        leaveAtHelper: "Leave-at Departure Helper",
        travelMinutes: "Estimated travel time (min)",
        cancelToken: "Cancel token",
        calledByStaff: "Called sooner by staff",
      },
      statuses: {
        WAITING: "Waiting",
        CALLED: "Called",
        IN_CONSULTATION: "In Consultation",
        COMPLETED: "Completed",
        CANCELLED: "Cancelled",
        NO_SHOW: "No Show",
      },
      auth: {
        loginTitle: "Sign in to CareQueue",
        registerTitle: "Create a Patient Account",
        email: "Email",
        password: "Password",
        fullName: "Full name",
        homeLocality: "Home locality (optional, never exact GPS)",
        consentLabel: "I accept the CareQueue Privacy Notice (DPDP Act 2023): my account details are used only for queue tokens and notifications, and I can export or delete my data anytime.",
      },
    },
  },
  ta: {
    translation: {
      appName: "கேர்கியூ (CareQueue)",
      tagline: "சென்னை மருத்துவமனை காத்திருப்பு நேரம்",
      emergencyBanner: "அவசர நிலைக்கு 108 (ஆம்புலன்ஸ்) அல்லது 112 ஐ அழைக்கவும். CareQueue அவசர சிகிச்சைக்கானது அல்ல; மருத்துவ ஆலோசனையும் வழங்காது.",
      pilotBanner: "சென்னை முன்னோட்டத் திட்டம் — © OpenStreetMap contributors தரவு. இணைந்த மருத்துவமனைகளில் மட்டுமே நேரடி வரிசை உள்ளது.",
      landingHeadline: "வீட்டிலிருந்து புறப்படும் முன் உங்கள் காத்திருப்பு நேரத்தை அறியுங்கள்.",
      landingSub: "சென்னையில் உள்ள அருகிலுள்ள மருத்துவமனைகள் மற்றும் கிளினிக்குகளைக் கண்டறிந்து, இணைந்த மையங்களில் நேரடி வரிசை நிலையைப் பாருங்கள்.",
      findCareCta: "அருகிலுள்ள மருத்துவமனையைத் தேடு",
      howItWorks: "எப்படி செயல்படுகிறது",
      nav: {
        findCare: "மருத்துவமனை தேடல்",
        myVisits: "என் வருகைகள்",
        profile: "சுயவிவரம்",
        doctor: "மருத்துவர்",
        reception: "வரவேற்பு",
        admin: "நிர்வாகம்",
        chennaiOps: "சென்னை இயக்கம்",
        designSystem: "வடிவமைப்பு",
        signIn: "உள்நுழை",
        signOut: "வெளியேறு",
      },
      location: {
        explainerTitle: "சென்னையில் அருகிலுள்ள மருத்துவச் சேவையைக் கண்டறியவும்",
        explainerBody: "தூரத்தின் அடிப்படையில் மருத்துவமனைகளை வரிசைப்படுத்த உங்கள் இருப்பிடம் ஒருமுறை மட்டுமே பயன்படுத்தப்படும். இது சேமிக்கப்படாது.",
        useMyLocation: "என் இருப்பிடத்தைப் பயன்படுத்து",
        orChooseArea: "அல்லது சென்னை பகுதியைத் தேர்ந்தெடுக்கவும்",
        searchPlaceholder: "சென்னையில் முகவரி அல்லது இடத்தைத் தேடுங்கள்",
        searchBtn: "தேடு",
        allLocalities: "அனைத்து பகுதிகள்",
        allTypes: "அனைத்து மையங்கள்",
        hospitalsOnly: "மருத்துவமனைகள்",
        clinicsOnly: "கிளினிக்குகள்",
        onboardedOnly: "நேரடி வரிசை உள்ளவை மட்டும்",
        discoveredNotice: "இந்த மருத்துவமனையில் நேரடி வரிசை இன்னும் இல்லை",
        callHospital: "அழைக்கவும்",
        directions: "வழிகாட்டி",
        askToJoin: "CareQueue-இல் இணைய கோரிக்கை விடுங்கள்",
        joinRequested: "கோரிக்கை பதிவு செய்யப்பட்டது",
      },
      token: {
        yourToken: "உங்கள் டோக்கன்",
        position: "வரிசை நிலை",
        ahead: "முன்னுள்ள நோயாளிகள்",
        estimatedWait: "கணிக்கப்பட்ட காத்திருப்பு",
        estimateOnly: "இது ஒரு மதிப்பீடு மட்டுமே — உத்தரவாதம் அல்ல",
        lastUpdated: "கடைசியாக புதுப்பிக்கப்பட்டது",
        leaveAtHelper: "புறப்படும் நேர உதவி",
        travelMinutes: "பயண நேரம் (நிமிடங்கள்)",
        cancelToken: "டோக்கனை ரத்து செய்",
        calledByStaff: "ஊழியரால் முன்னுரிமை அளிக்கப்பட்டது",
      },
      statuses: {
        WAITING: "காத்திருப்பு",
        CALLED: "அழைக்கப்பட்டது",
        IN_CONSULTATION: "ஆலோசனையில்",
        COMPLETED: "முடிந்தது",
        CANCELLED: "ரத்து செய்யப்பட்டது",
        NO_SHOW: "வரவில்லை",
      },
      auth: {
        loginTitle: "CareQueue உள்நுழைவு",
        registerTitle: "நோயாளர் கணக்கு உருவாக்கவும்",
        email: "மின்னஞ்சல்",
        password: "கடவுச்சொல்",
        fullName: "முழு பெயர்",
        homeLocality: "பகுதி (விருப்பமானது)",
        consentLabel: "CareQueue தனியுரிமை அறிவிப்பை (DPDP Act 2023) ஏற்கிறேன்.",
      },
    },
  },
};

function getStoredLang(): string {
  try {
    if (typeof window !== "undefined" && window.localStorage && typeof window.localStorage.getItem === "function") {
      return window.localStorage.getItem("cq_lang") || "en";
    }
  } catch {
    // Ignore storage access errors in restricted/test environments
  }
  return "en";
}

i18n.use(initReactI18next).init({
  resources,
  lng: getStoredLang(),
  fallbackLng: "en",
  interpolation: { escapeValue: false },
});

i18n.on("languageChanged", (lng) => {
  try {
    if (typeof window !== "undefined" && window.localStorage && typeof window.localStorage.setItem === "function") {
      window.localStorage.setItem("cq_lang", lng);
    }
  } catch {
    // Ignore storage access errors
  }
  if (typeof document !== "undefined") {
    document.documentElement.lang = lng;
  }
});

if (typeof document !== "undefined") {
  document.documentElement.lang = i18n.language;
}

export default i18n;
