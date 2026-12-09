import {
  ACCESS_TOKEN_KEY,
  REFRESH_TOKEN_KEY,
  deleteItemAsync,
  getItemAsync,
} from './tokenStorage';

const API_BASE_URL = process.env.EXPO_PUBLIC_API_BASE_URL;

async function clearLocalTokens() {
  await deleteItemAsync(ACCESS_TOKEN_KEY);
  await deleteItemAsync(REFRESH_TOKEN_KEY);
}

export async function logoutUser() {
  const refresh = await getItemAsync(REFRESH_TOKEN_KEY);

  if (!refresh) {
    await clearLocalTokens();
    return {
      success: true,
      message: 'Sesi lokal berhasil diakhiri.',
    };
  }

  if (!API_BASE_URL) {
    throw new Error('Alamat API HealthCoach belum dikonfigurasi.');
  }

  let response;

  try {
    response = await fetch(`${API_BASE_URL}/auth/logout/`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ refresh }),
    });
  } catch {
    throw new Error(
      'Tidak dapat menghubungi server untuk logout. Coba lagi.'
    );
  }

  let result;

  try {
    result = await response.json();
  } catch {
    throw new Error('Respons logout tidak dapat dibaca.');
  }

  // Refresh yang kedaluwarsa, sudah di-blacklist, atau tidak valid tidak dapat
  // dinonaktifkan lagi di server. Bersihkan sesi lokal agar pengguna tetap bisa logout.
  if (response.status === 400 || response.status === 401) {
    await clearLocalTokens();
    return {
      success: true,
      message: 'Sesi lokal berhasil diakhiri.',
    };
  }

  if (!response.ok || result.success === false) {
    throw new Error(
      result.error?.message ||
      result.detail ||
      'Logout gagal. Silakan coba kembali.'
    );
  }

  await clearLocalTokens();

  return result;
}
