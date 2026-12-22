import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { fr } from './locales/fr.js';
import { en } from './locales/en.js';

const STORAGE_KEY = 'recrutia_lang';
const DICTS = { fr, en };
const LOCALES = { fr: 'fr-FR', en: 'en-GB' };

const I18nContext = createContext(null);

function getInitialLang() {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved === 'fr' || saved === 'en') return saved;
  } catch {
    // Ignore storage errors
  }
  return 'fr';
}

function getNestedValue(obj, path) {
  return path.split('.').reduce((acc, part) => (acc && acc[part] !== undefined ? acc[part] : undefined), obj);
}

function interpolate(str, params) {
  if (!params || typeof str !== 'string') return str;
  return str.replace(/\{\{(\w+)\}\}/g, (_, key) =>
    params[key] !== undefined && params[key] !== null ? String(params[key]) : '',
  );
}

export function I18nProvider({ children }) {
  const [lang, setLangState] = useState(getInitialLang);

  const setLang = useCallback((nextLang) => {
    const safeLang = nextLang === 'en' ? 'en' : 'fr';
    setLangState(safeLang);
    try {
      window.localStorage.setItem(STORAGE_KEY, safeLang);
    } catch {
      // Ignore storage errors
    }
  }, []);

  useEffect(() => {
    if (typeof document !== 'undefined') {
      document.documentElement.lang = lang;
    }
  }, [lang]);

  const locale = LOCALES[lang] || 'fr-FR';

  const t = useCallback(
    (key, params) => {
      const primary = getNestedValue(DICTS[lang], key);
      if (typeof primary === 'string') return interpolate(primary, params);
      const fallback = getNestedValue(DICTS.fr, key);
      if (typeof fallback === 'string') return interpolate(fallback, params);
      return key;
    },
    [lang],
  );

  const tr = useCallback(
    (text) => {
      if (typeof text !== 'string' || !text) return text;
      if (lang === 'fr') return text;
      return DICTS.en.exact[text] ?? text;
    },
    [lang],
  );

  const formatDate = useCallback(
    (value, options) => {
      try {
        const d = value instanceof Date ? value : new Date(value);
        if (Number.isNaN(d.getTime())) return String(value ?? '');
        return new Intl.DateTimeFormat(locale, options).format(d);
      } catch {
        return String(value ?? '');
      }
    },
    [locale],
  );

  const formatNumber = useCallback(
    (value, options) => {
      try {
        return new Intl.NumberFormat(locale, options).format(value);
      } catch {
        return String(value ?? '');
      }
    },
    [locale],
  );

  const value = useMemo(
    () => ({ lang, setLang, locale, t, tr, formatDate, formatNumber }),
    [lang, setLang, locale, t, tr, formatDate, formatNumber],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useI18n() {
  const ctx = useContext(I18nContext);
  if (!ctx) {
    return {
      lang: 'fr',
      setLang: () => {},
      locale: 'fr-FR',
      t: (key) => getNestedValue(DICTS.fr, key) ?? key,
      tr: (text) => text,
      formatDate: (v) => String(v ?? ''),
      formatNumber: (v) => String(v ?? ''),
    };
  }
  return ctx;
}
