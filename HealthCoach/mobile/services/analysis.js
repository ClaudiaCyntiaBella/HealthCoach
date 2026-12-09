import { authenticatedFetch } from './tokenManager';
import { File } from 'expo-file-system';
import { fetch } from 'expo/fetch';
import { Platform } from 'react-native';

const API_BASE_URL = process.env.EXPO_PUBLIC_API_BASE_URL;

const MAX_PHOTOS = 3;
const MAX_IMAGE_SIZE = 5 * 1024 * 1024;
const MAX_TOTAL_SIZE = 20 * 1024 * 1024;

const MIME_TYPES = {
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp',
};

const EXTENSIONS_BY_MIME_TYPE = {
  'image/jpeg': 'jpg',
  'image/jpg': 'jpg',
  'image/png': 'png',
  'image/webp': 'webp',
};

function getExtension(photo) {
  const sourceName = photo.fileName || photo.file?.name || photo.uri || '';
  const extension = sourceName.split('?')[0].split('.').pop().toLowerCase();

  if (MIME_TYPES[extension]) {
    return extension;
  }

  const mimeType = (photo.mimeType || photo.file?.type || '').toLowerCase();
  return EXTENSIONS_BY_MIME_TYPE[mimeType] || '';
}

function getWebFile(photo, index) {
  const file = photo.file;

  if (!file || typeof file.size !== 'number') {
    throw new Error(`Foto ${index + 1} tidak dapat dibaca oleh browser.`);
  }

  return file;
}

function preparePhoto(photo, index) {
  const extension = getExtension(photo);
  const type = MIME_TYPES[extension];

  if (!type) {
    throw new Error('Format foto harus JPG, JPEG, PNG, atau WEBP.');
  }

  // Di Web, expo-image-picker menyediakan objek File browser pada asset.file.
  // expo-file-system tidak mendukung File berbasis URI di Web.
  const file = Platform.OS === 'web'
    ? getWebFile(photo, index)
    : new File(photo.uri);

  if (Platform.OS !== 'web' && !file.exists) {
    throw new Error(`Foto ${index + 1} tidak ditemukan di perangkat.`);
  }

  const size = file.size;

  if (typeof size !== 'number' || !Number.isFinite(size)) {
    throw new Error(`Ukuran foto ${index + 1} tidak dapat diverifikasi.`);
  }

  if (size > MAX_IMAGE_SIZE) {
    throw new Error(`Foto ${index + 1} melebihi batas 5 MB.`);
  }

  return {
    extension,
    file,
    size,
    name: `healthcoach_${index + 1}.${extension}`,
  };
}

export async function analyzeFood(photos) {
  const selected = photos.filter(Boolean);

  if (selected.length === 0) {
    throw new Error('Pilih minimal satu foto makanan.');
  }

  if (selected.length > MAX_PHOTOS) {
    throw new Error('Maksimal tiga foto dalam satu analisis.');
  }

  const preparedPhotos = selected.map(preparePhoto);

  const totalSize = preparedPhotos.reduce(
    (sum, photo) => sum + photo.size,
    0
  );

  if (totalSize > MAX_TOTAL_SIZE) {
    throw new Error('Total ukuran foto melebihi 20 MB.');
  }

  const formData = new FormData();

  preparedPhotos.forEach((photo) => {
    formData.append(
      'images',
      photo.file,
      photo.name
    );
  });

  if (!API_BASE_URL) {
    throw new Error('Alamat API HealthCoach belum dikonfigurasi.');
  }


  let response;

  try {
    response = await authenticatedFetch(
      `${API_BASE_URL}/analyze/`,
      {
        method: 'POST',
        body: formData,
      },
      fetch
    );
  } catch (error) {
    console.error('[HealthCoach Upload] Fetch gagal:', error);
    throw new Error(
      `Upload gagal: ${error.message || 'Kesalahan jaringan tidak diketahui'}`
    );
  }

  let result;

  try {
    result = await response.json();
  } catch {
    throw new Error(
      'Server mengembalikan respons yang tidak dapat dibaca.'
    );
  }

  if (!response.ok || result.success === false) {
    const details = result.error?.details;
    const validationMessage = details
      ? Object.values(details).flat().join('\n')
      : null;

    throw new Error(
      validationMessage ||
      result.error?.message ||
      'Analisis makanan gagal. Silakan coba kembali.'
    );
  }

  return result;
}
