import { Platform } from 'react-native';
import * as SecureStore from 'expo-secure-store';

export const ACCESS_TOKEN_KEY = 'hc_access_token';
export const REFRESH_TOKEN_KEY = 'hc_refresh_token';

function getWebStorage() {
  if (
    typeof globalThis === 'undefined' ||
    !globalThis.localStorage
  ) {
    throw new Error('Penyimpanan lokal browser tidak tersedia.');
  }

  return globalThis.localStorage;
}

export async function setItemAsync(key, value) {
  if (Platform.OS !== 'web') {
    return SecureStore.setItemAsync(key, value);
  }

  try {
    getWebStorage().setItem(key, value);
  } catch {
    throw new Error('Sesi tidak dapat disimpan di browser.');
  }
}

export async function getItemAsync(key) {
  if (Platform.OS !== 'web') {
    return SecureStore.getItemAsync(key);
  }

  try {
    return getWebStorage().getItem(key);
  } catch {
    throw new Error('Sesi tidak dapat dibaca dari browser.');
  }
}

export async function deleteItemAsync(key) {
  if (Platform.OS !== 'web') {
    return SecureStore.deleteItemAsync(key);
  }

  try {
    getWebStorage().removeItem(key);
  } catch {
    throw new Error('Sesi tidak dapat dihapus dari browser.');
  }
}
