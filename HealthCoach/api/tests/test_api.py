from types import SimpleNamespace

from api.services.gemini import FoodIdentification
from api.services.estimation import NutritionEstimation

from io import BytesIO
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from api.exceptions import (
    GeminiAuthenticationError,
    GeminiQuotaError,
    GeminiResponseError,
)
from api.services.gemini import MultiPhotoValidation


def make_image(name="food.jpg", image_format="JPEG", size=(20, 20)):
    """Membuat gambar sementara untuk pengujian upload API."""
    buffer = BytesIO()
    Image.new("RGB", size, color="orange").save(
        buffer,
        format=image_format,
    )
    return SimpleUploadedFile(
        name,
        buffer.getvalue(),
        content_type="image/jpeg",
    )


class HealthEndpointTests(SimpleTestCase):
    """Pengujian endpoint kesehatan backend HealthCoach."""

    def setUp(self):
        self.client = APIClient()

    def test_health_endpoint(self):
        response = self.client.get(reverse("api:health"))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.assertEqual(response.json()["status"], "ok")


def valid_photo_validation():
    return MultiPhotoValidation(
        status="VALID",
        message="Semua foto valid dan menunjukkan satu makanan atau porsi yang sama.",
        slots=[],
        invalid_slots=[],
        notes="",
    )


class FoodAnalysisEndpointTests(TestCase):
    """Pengujian request, response, dan error endpoint analisis."""

    def setUp(self):
        self.client = APIClient()
        self.user = get_user_model().objects.create_user(
            username="analysis_api_user",
            email="analysis_api@example.com",
            password="PasswordUji!2026",
        )
        token = RefreshToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")
        validation_patcher = patch(
            "api.services.pipeline.validate_image_set",
            return_value=valid_photo_validation(),
        )
        validation_patcher.start()
        self.addCleanup(validation_patcher.stop)


    @patch("api.services.pipeline.generate_recommendation")
    @patch("api.services.pipeline.estimate_nutrition")
    @patch("api.services.pipeline.get_nutrition_repository")
    @patch("api.services.pipeline.identify_food")
    def test_api_returns_ai_estimation_from_pipeline(
        self,
        identify_mock,
        repository_mock,
        estimation_mock,
        recommendation_mock,
    ):
        # Hasil identifikasi dari AI Aril
        identify_mock.return_value = FoodIdentification(
            food_name="Makanan Uji",
            canonical_food_name=None,
            confidence="sedang",
            ingredients=[],
            notes="Makanan berhasil dikenali.",
        )

        # Simulasi hasil repository Yuli:
        # makanan tidak ditemukan di dataset.
        match = SimpleNamespace(
            normalized_name="makanan uji",
            matching_status="NOT_MATCHED",
            duplicate_count=0,
            match_method=None,
            reference_name=None,
            nutrition=None,
        )
        repository_mock.return_value.find_for_identification.return_value = match

        # Simulasi estimasi yang dihasilkan AI Aril
        estimated_nutrition = {
            "calories": "250",
            "proteins": "10",
            "carbohydrate": "30",
            "fat": "8",
        }

        estimation_mock.return_value = NutritionEstimation(
            nutrition=estimated_nutrition,
            note="Nilai merupakan perkiraan berdasarkan foto.",
        )

        recommendation_mock.return_value = {
            "recommendation": "Perhatikan variasi makanan.",
            "details": {
                "saran": "Tambahkan sayuran.",
                "alasan": "Melengkapi variasi makanan.",
                "pendamping_alternatif": "Sayuran.",
                "catatan_nutrisi": "Nilai merupakan estimasi.",
            },
            "note": "Informasi nutrisi bersifat estimasi.",
        }

        # Request masuk melalui endpoint Django sebenarnya
        response = self.client.post(
            reverse("api:analyze"),
            data={"images": [make_image()]},
            format="multipart",
        )

        body = response.json()

        # Pemeriksaan respons Backend & API Tiwi
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["success"])

        self.assertEqual(
            body["data"]["nutrition_source"],
            "AI_ESTIMATED",
        )
        self.assertEqual(
            body["data"]["matching"]["status"],
            "NOT_MATCHED",
        )
        self.assertEqual(
            body["data"]["nutrition"],
            estimated_nutrition,
        )
        self.assertIn(
            "estimasi",
            body["data"]["estimation_note"].lower(),
        )

        self.assertIn(
            "Nilai merupakan perkiraan berdasarkan foto.",
            body["data"]["estimation_note"],
        )

        repository_mock.return_value.find_for_identification.assert_called_once_with(
            "Makanan Uji",
            None,
        )
        estimation_mock.assert_called_once()
        recommendation_mock.assert_called_once_with(
            match,
            nutrition=estimated_nutrition,
            nutrition_source="AI_ESTIMATED",
        )


    @patch("api.services.pipeline.generate_recommendation")
    @patch("api.services.pipeline.estimate_nutrition")
    @patch("api.services.pipeline.get_nutrition_repository")
    @patch("api.services.pipeline.identify_food")
    def test_api_returns_dataset_nutrition_from_pipeline(
        self,
        identify_mock,
        repository_mock,
        estimation_mock,
        recommendation_mock,
    ):
        # Simulasi hasil identifikasi makanan dari Aril
        identify_mock.return_value = FoodIdentification(
            food_name="Nasi Goreng",
            canonical_food_name=None,
            confidence="tinggi",
            ingredients=[],
            notes="Makanan berhasil dikenali.",
        )

        # Data nutrisi yang berasal dari repository Yuli
        dataset_nutrition = {
            "id": "773",
            "name": "Nasi Goreng",
            "calories": "276.0",
            "proteins": "3.2",
            "carbohydrate": "30.2",
            "fat": "3.2",
            "image": "",
        }

        match = SimpleNamespace(
            normalized_name="nasi goreng",
            matching_status="MATCHED",
            duplicate_count=1,
            match_method="EXACT",
            reference_name=None,
            nutrition=dataset_nutrition,
        )

        repository_mock.return_value.find_for_identification.return_value = match

        recommendation_mock.return_value = {
            "recommendation": "Tambahkan sayuran sebagai pelengkap.",
            "details": {
                "saran": "Tambahkan sayuran.",
                "alasan": "Melengkapi variasi makanan.",
                "pendamping_alternatif": "Sayuran segar.",
                "catatan_nutrisi": "Menggunakan data dataset.",
            },
            "note": "Informasi nutrisi berasal dari dataset.",
        }

        # Request melewati endpoint dan pipeline asli
        response = self.client.post(
            reverse("api:analyze"),
            data={"images": [make_image()]},
            format="multipart",
        )

        body = response.json()

        # Pemeriksaan respons Backend & API Tiwi
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["success"])

        self.assertEqual(
            body["data"]["nutrition_source"],
            "DATASET",
        )
        self.assertEqual(
            body["data"]["nutrition"],
            dataset_nutrition,
        )
        self.assertEqual(
            body["data"]["matching"]["status"],
            "MATCHED",
        )
        self.assertEqual(
            body["data"]["matching"]["method"],
            "EXACT",
        )
        self.assertIsNone(
            body["data"]["estimation_note"]
        )

        # Estimasi AI tidak boleh dipanggil jika dataset cocok
        estimation_mock.assert_not_called()

        repository_mock.return_value.find_for_identification.assert_called_once_with(
            "Nasi Goreng",
            None,
        )
        recommendation_mock.assert_called_once_with(
            match,
            nutrition=dataset_nutrition,
            nutrition_source="DATASET",
        )


    @patch("api.services.pipeline.generate_recommendation")
    @patch("api.services.pipeline.estimate_nutrition")
    @patch("api.services.pipeline.get_nutrition_repository")
    @patch("api.services.pipeline.identify_food")
    def test_api_returns_unavailable_nutrition_from_pipeline(
        self,
        identify_mock,
        repository_mock,
        estimation_mock,
        recommendation_mock,
    ):
        identify_mock.return_value = FoodIdentification(
            food_name="Makanan Uji",
            canonical_food_name=None,
            confidence="sedang",
            ingredients=[],
            notes="Makanan teridentifikasi.",
        )

        match = SimpleNamespace(
            identified_name="Makanan Uji",
            identification_status="IDENTIFIED",
            normalized_name="makanan uji",
            matching_status="NOT_MATCHED",
            duplicate_count=0,
            match_method=None,
            reference_name=None,
            nutrition=None,
        )

        repository_mock.return_value.find_for_identification.return_value = match

        estimation_mock.return_value = NutritionEstimation(
            nutrition=None,
            note="Estimasi tidak tersedia karena informasi porsi tidak cukup.",
        )

        recommendation_mock.return_value = {
            "recommendation": "Informasi nutrisi belum tersedia.",
            "details": {
                "saran": "Gunakan foto yang lebih jelas.",
                "alasan": "Data nutrisi belum tersedia.",
                "pendamping_alternatif": "Tidak tersedia.",
                "catatan_nutrisi": "Tidak ada data nutrisi.",
            },
            "note": "Nutrisi tidak tersedia.",
        }

        response = self.client.post(
            reverse("api:analyze"),
            data={"images": [make_image()]},
            format="multipart",
        )

        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["success"])
        self.assertEqual(
            body["data"]["nutrition_source"],
            "UNAVAILABLE",
        )
        self.assertIsNone(body["data"]["nutrition"])
        self.assertEqual(
            body["data"]["matching"]["status"],
            "NOT_MATCHED",
        )
        self.assertEqual(
            body["data"]["estimation_note"],
            "Estimasi tidak tersedia karena informasi porsi tidak cukup.",
        )

        estimation_mock.assert_called_once()
        recommendation_mock.assert_called_once_with(
            match,
            nutrition=None,
            nutrition_source="UNAVAILABLE",
        )


    @patch("api.services.pipeline.generate_recommendation")
    @patch("api.services.pipeline.estimate_nutrition")
    @patch("api.services.pipeline.get_nutrition_repository")
    @patch("api.services.pipeline.identify_food")
    def test_api_returns_unknown_from_pipeline(
        self,
        identify_mock,
        repository_mock,
        estimation_mock,
        recommendation_mock,
    ):
        identify_mock.return_value = FoodIdentification(
            food_name=None,
            canonical_food_name=None,
            confidence="rendah",
            ingredients=[],
            notes="Objek tidak dapat dikenali sebagai makanan.",
            image_category="UNCERTAIN",
        )

        response = self.client.post(
            reverse("api:analyze"),
            data={"images": [make_image()]},
            format="multipart",
        )

        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["success"])
        self.assertEqual(
            body["data"]["identification"]["identification_status"],
            "UNKNOWN",
        )
        self.assertEqual(
            body["data"]["nutrition_source"],
            "UNAVAILABLE",
        )
        self.assertIsNone(body["data"]["nutrition"])
        self.assertIsNone(body["data"]["estimation_note"])

        # UNKNOWN tidak boleh menjalankan estimasi nutrisi AI.
        estimation_mock.assert_not_called()
        repository_mock.assert_not_called()
        recommendation_mock.assert_not_called()
        self.assertIn("tidak dapat dikenali dengan jelas", body["data"]["recommendation"])


    # ==========================================================
    # 1. VALIDASI INPUT FOTO
    # ==========================================================

    def test_images_are_required(self):
        response = self.client.post(
            reverse("api:analyze"),
            data={},
            format="multipart",
        )

        body = response.json()

        self.assertEqual(response.status_code, 400)
        self.assertFalse(body["success"])
        self.assertEqual(
            body["error"]["code"],
            "VALIDATION_ERROR",
        )

    def test_rejects_four_images_with_validation_error(self):
        response = self.client.post(
            reverse("api:analyze"),
            data={
                "images": [
                    make_image("one.jpg"),
                    make_image("two.jpg"),
                    make_image("three.jpg"),
                    make_image("four.jpg"),
                ]
            },
            format="multipart",
        )

        body = response.json()

        self.assertEqual(response.status_code, 400)
        self.assertFalse(body["success"])
        self.assertEqual(
            body["error"]["code"],
            "VALIDATION_ERROR",
        )
        self.assertIn("Maksimal 3 foto", str(body["error"]["details"]))

    @patch("api.views.analyze_food_images")
    def test_accepts_three_images_for_authenticated_user(self, analyze_mock):
        analyze_mock.return_value = {
            "identification": {"identification_status": "UNKNOWN"},
        }

        response = self.client.post(
            reverse("api:analyze"),
            data={
                "images": [
                    make_image("top.jpg"),
                    make_image("side.jpg"),
                    make_image("detail.jpg"),
                ]
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["meta"]["images_received"], 3)
        analyze_mock.assert_called_once()


    # ==========================================================
    # 2. PENANGANAN ERROR GEMINI MELALUI API
    # ==========================================================

    @override_settings(GEMINI_API_KEY="")
    def test_missing_api_key_returns_safe_service_error(self):
        response = self.client.post(
            reverse("api:analyze"),
            data={"images": [make_image()]},
            format="multipart",
        )

        body = response.json()

        self.assertEqual(response.status_code, 503)
        self.assertFalse(body["success"])
        self.assertEqual(
            body["error"]["code"],
            "GEMINI_NOT_CONFIGURED",
        )
        self.assertNotIn(
            "API_KEY",
            body["error"]["message"],
        )

    @patch(
        "api.views.analyze_food_images",
        side_effect=GeminiQuotaError(),
    )
    def test_quota_error_keeps_its_http_status(
        self,
        _analyze_mock,
    ):
        response = self.client.post(
            reverse("api:analyze"),
            data={"images": [make_image()]},
            format="multipart",
        )

        body = response.json()

        self.assertEqual(response.status_code, 429)
        self.assertFalse(body["success"])
        self.assertEqual(
            body["error"]["code"],
            "GEMINI_QUOTA_EXCEEDED",
        )

    @patch(
        "api.views.analyze_food_images",
        side_effect=GeminiAuthenticationError(),
    )
    def test_access_error_is_not_reported_as_not_configured(
        self,
        _analyze_mock,
    ):
        response = self.client.post(
            reverse("api:analyze"),
            data={"images": [make_image()]},
            format="multipart",
        )

        body = response.json()

        self.assertEqual(response.status_code, 502)
        self.assertFalse(body["success"])
        self.assertEqual(
            body["error"]["code"],
            "GEMINI_ACCESS_DENIED",
        )

    # ==========================================================
    # 3. RESPONS SUKSES ANALISIS MAKANAN
    # ==========================================================

    @patch("api.views.analyze_food_images")
    def test_returns_consistent_success_payload(
        self,
        analyze_mock,
    ):
        analyze_mock.return_value = {
            "identification": {
                "food_name": "Nasi Goreng",
                "canonical_food_name": "Nasi Goreng",
                "identification_status": "IDENTIFIED",
                "confidence": "tinggi",
                "ingredients": [],
                "notes": "",
            },
            "matching": {
                "normalized_name": "nasi goreng",
                "status": "MATCHED",
                "duplicate_count": 1,
                "method": "EXACT",
                "reference_name": None,
            },
            "nutrition": {
                "id": "773",
                "name": "Nasi Goreng",
                "calories": "276.0",
                "proteins": "3.2",
                "fat": "3.2",
                "carbohydrate": "30.2",
                "image": "",
            },
            "recommendation": (
                "Berdasarkan data nutrisi dataset HealthCoach, "
                "pilih porsi sesuai kebutuhan."
            ),
            "recommendation_details": {
                "saran": "Tambahkan sayuran sebagai pelengkap.",
                "alasan": "Data nutrisi tersedia pada dataset.",
                "pendamping_alternatif": (
                    "Sayuran segar dapat menjadi pilihan."
                ),
                "catatan_nutrisi": (
                    "Lihat panel nutrisi untuk data lengkap."
                ),
            },
            "note": "Informasi umum.",
        }

        response = self.client.post(
            reverse("api:analyze"),
            data={
                "images": [
                    make_image("front.jpg"),
                    make_image("side.jpg"),
                ]
            },
            format="multipart",
        )

        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["success"])
        self.assertEqual(
            body["meta"]["images_received"],
            2,
        )
        self.assertTrue(body["meta"]["request_id"])
        self.assertEqual(
            body["data"]["identification"]["food_name"],
            "Nasi Goreng",
        )
        self.assertEqual(
            body["data"]["matching"]["status"],
            "MATCHED",
        )
        self.assertEqual(
            body["data"]["matching"]["method"],
            "EXACT",
        )
        self.assertEqual(
            body["data"]["nutrition"]["name"],
            "Nasi Goreng",
        )

        analyze_mock.assert_called_once()

    # ==========================================================
    # 4. KOMPATIBILITAS FRONTEND LAMA
    # ==========================================================

    @patch("api.views.analyze_food_images")
    def test_legacy_single_image_field_is_supported(
        self,
        analyze_mock,
    ):
        analyze_mock.return_value = {
            "identification": {},
            "matching": {},
            "nutrition": None,
            "recommendation": "",
            "recommendation_details": {},
            "note": "",
        }

        response = self.client.post(
            reverse("api:analyze"),
            data={"image": make_image()},
            format="multipart",
        )

        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["success"])
        self.assertEqual(
            body["meta"]["images_received"],
            1,
        )

        analyze_mock.assert_called_once()

    # ==========================================================
    # 5. CANONICAL MATCHING - PENGUJIAN BARU TIWI
    # ==========================================================

    @patch("api.views.analyze_food_images")
    def test_canonical_matching_response(self, analyze_mock):
        analyze_mock.return_value = {
            "identification": {
                "food_name": "Nasi Goreng Ayam",
                "canonical_food_name": "Nasi Goreng",
                "identification_status": "IDENTIFIED",
            },
            "matching": {
                "normalized_name": "nasi goreng ayam",
                "status": "MATCHED",
                "duplicate_count": 1,
                "method": "CANONICAL",
                "reference_name": "Nasi Goreng",
            },
            "nutrition": {
                "name": "Nasi Goreng",
                "calories": "276.0",
            },
            "recommendation": (
                "Tambahkan sayuran sebagai pendamping."
            ),
            "recommendation_details": {
                "saran": "Tambahkan sayuran.",
                "alasan": "Sebagai pelengkap hidangan.",
                "pendamping_alternatif": "Sayuran segar.",
                "catatan_nutrisi": (
                    "Nilai nutrisi berasal dari makanan referensi."
                ),
            },
            "note": (
                "Data nutrisi menggunakan referensi Nasi Goreng. "
                "Nilai sebenarnya dapat berbeda."
            ),
        }

        response = self.client.post(
            reverse("api:analyze"),
            data={"images": [make_image()]},
            format="multipart",
        )

        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["success"])
        self.assertEqual(
            body["data"]["identification"]["food_name"],
            "Nasi Goreng Ayam",
        )
        self.assertEqual(
            body["data"]["matching"]["status"],
            "MATCHED",
        )
        self.assertEqual(
            body["data"]["matching"]["method"],
            "CANONICAL",
        )
        self.assertEqual(
            body["data"]["matching"]["reference_name"],
            "Nasi Goreng",
        )
        self.assertEqual(
            body["data"]["nutrition"]["name"],
            "Nasi Goreng",
        )
        self.assertIn(
            "referensi",
            body["data"]["note"].lower(),
        )

        analyze_mock.assert_called_once()

    # ==========================================================
    # 6. UNKNOWN TANPA NUTRISI - PENGUJIAN BARU TIWI
    # ==========================================================

    @patch("api.views.analyze_food_images")
    def test_unknown_food_returns_no_nutrition(
        self,
        analyze_mock,
    ):
        analyze_mock.return_value = {
            "identification": {
                "food_name": None,
                "canonical_food_name": None,
                "identification_status": "UNKNOWN",
            },
            "matching": {
                "normalized_name": "",
                "status": "NOT_MATCHED",
                "duplicate_count": 0,
                "method": None,
                "reference_name": None,
            },
            "nutrition": None,
            "recommendation": (
                "Foto belum dapat dikenali sebagai makanan."
            ),
            "recommendation_details": {
                "saran": "Ambil ulang foto yang lebih jelas.",
                "alasan": "Objek belum dapat dikenali.",
                "pendamping_alternatif": "Tidak tersedia.",
                "catatan_nutrisi": "Tidak ada data nutrisi.",
            },
            "note": "Tidak ada data nutrisi.",
        }

        response = self.client.post(
            reverse("api:analyze"),
            data={"images": [make_image()]},
            format="multipart",
        )

        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["success"])
        self.assertEqual(
            body["data"]["identification"][
                "identification_status"
            ],
            "UNKNOWN",
        )
        self.assertEqual(
            body["data"]["matching"]["status"],
            "NOT_MATCHED",
        )
        self.assertIsNone(
            body["data"]["nutrition"]
        )
        self.assertIsNone(
            body["data"]["matching"]["reference_name"]
        )

        analyze_mock.assert_called_once()

    # ==========================================================
    # 7. INVALID GEMINI RESPONSE - PENGUJIAN BARU TIWI
    # ==========================================================

    @patch(
        "api.views.analyze_food_images",
        side_effect=GeminiResponseError(),
    )
    def test_invalid_gemini_response_returns_safe_error(
        self,
        _analyze_mock,
    ):
        response = self.client.post(
            reverse("api:analyze"),
            data={"images": [make_image()]},
            format="multipart",
        )

        body = response.json()

        self.assertEqual(response.status_code, 502)
        self.assertFalse(body["success"])
        self.assertEqual(
            body["error"]["code"],
            "GEMINI_INVALID_RESPONSE",
        )
        self.assertEqual(
            body["error"]["message"],
            "Layanan AI memberikan respons yang tidak dapat diproses.",
        )
        self.assertIsNone(
            body["error"]["details"]
        )
        self.assertNotIn(
            "Traceback",
            body["error"]["message"],
        )


class FoodAnalysisAuthenticationTests(TestCase):
    """Endpoint analisis wajib dilindungi JWT sebelum pipeline dijalankan."""

    def setUp(self):
        self.client = APIClient()
        self.url = reverse("api:analyze")
        self.user = get_user_model().objects.create_user(
            username="analysis_auth_user",
            email="analysis_auth@example.com",
            password="PasswordUji!2026",
        )

    def test_analysis_without_token_is_rejected(self):
        response = self.client.post(
            self.url,
            data={"images": [make_image()]},
            format="multipart",
        )

        self.assertEqual(response.status_code, 401)

    def test_analysis_with_invalid_token_is_rejected(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer token_tidak_valid")

        response = self.client.post(
            self.url,
            data={"images": [make_image()]},
            format="multipart",
        )

        self.assertEqual(response.status_code, 401)

    def test_analysis_with_expired_token_is_rejected(self):
        expired_token = AccessToken.for_user(self.user)
        expired_token.set_exp(lifetime=timedelta(seconds=-10))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {expired_token}")

        response = self.client.post(
            self.url,
            data={"images": [make_image()]},
            format="multipart",
        )

        self.assertEqual(response.status_code, 401)

    @patch("api.views.analyze_food_images")
    def test_analysis_with_valid_token_reaches_pipeline(self, analyze_mock):
        token = RefreshToken.for_user(self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")
        analyze_mock.return_value = {
            "identification": {"identification_status": "UNKNOWN"},
        }

        response = self.client.post(
            self.url,
            data={"images": [make_image()]},
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        analyze_mock.assert_called_once()

    def test_logged_out_refresh_cannot_create_new_analysis_session(self):
        refresh = RefreshToken.for_user(self.user)
        refresh.blacklist()

        refresh_response = self.client.post(
            reverse("api:refresh"),
            {"refresh": str(refresh)},
            format="json",
        )
        self.assertEqual(refresh_response.status_code, 401)

        response = self.client.post(
            self.url,
            data={"images": [make_image()]},
            format="multipart",
        )
        self.assertEqual(response.status_code, 401)
