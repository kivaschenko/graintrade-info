<template>
  <div id="app">
    <NavbarMenu />
    <router-view />
    <FooterPage @open-cookie-settings="openCookieSettings" />
    <CookieConsentBanner
      :status="cookieStatus"
      :open-settings="showCookieSettings"
      @update-consent="updateConsent"
      @close-settings="closeCookieSettings"
    />
  </div>
</template>

<script>
import NavbarMenu from './components/NavbarMenu.vue'; // Adjust path as needed
import FooterPage from './components/FooterPage.vue';
import CookieConsentBanner from './components/CookieConsentBanner.vue';
import {
  loadConsent,
  saveConsent,
  getConsentStatus,
} from './utils/cookie-consent';

export default {
  name: 'App',
  components: {
    NavbarMenu,
    FooterPage,
    CookieConsentBanner,
  },
  data() {
    const storedConsent = loadConsent();
    return {
      cookieStatus: getConsentStatus(storedConsent),
      showCookieSettings: false,
    };
  },
  methods: {
    updateConsent() {
      saveConsent({});
      const normalized = loadConsent();
      this.cookieStatus = getConsentStatus(normalized);
      this.showCookieSettings = false;
    },
    openCookieSettings() {
      this.showCookieSettings = true;
    },
    closeCookieSettings() {
      this.showCookieSettings = false;
    },
  },
}
</script>

<style>
#app {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  /* Theme styles are handled by graintrade-theme.css */
}

/* Ensure main content area grows to fill space */
.router-view {
  flex: 1;
}
</style>