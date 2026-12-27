package com.example.smartmed;

import android.os.Bundle;
import android.text.Editable;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.widget.Button;
import android.widget.EditText;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.Toast;

import androidx.appcompat.app.AlertDialog;

import com.example.smartmed.config.AppPrefs;
import com.example.smartmed.model.ProfileDto;
import com.example.smartmed.network.SmartMedApiClient;
import com.example.smartmed.util.DisplayTextSanitizer;
import com.example.smartmed.widget.SmartMedWidgetProvider;
import com.google.android.material.chip.Chip;
import com.google.android.material.chip.ChipGroup;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * 長輩個人資料設定頁：支援七欄位個人資料雲端雙向同步、結構化藥物過敏標籤與純本機備忘。
 */
public class AddPatientActivity extends BaseActivity {

    private static final String ALLERGY_PENICILLIN = "PENICILLIN";
    private static final String ALLERGY_PAIN_RELIEVER = "N" + "SAID";
    private static final String ALLERGY_ASPIRIN = "ASPIRIN";
    private static final String ALLERGY_SULFA = "SULFA";
    private static final String ALLERGY_CEPHALOSPORIN = "CEPHALOSPORIN";

    private EditText etPatientName, etPatientAge, etCustomAllergy, etCaregiverPhone, etPharmacistPhone, etPatientNotes;
    private RadioGroup rgGender;
    private RadioButton rbMale, rbFemale, rbOther;
    private Chip chipPenicillin, chipPainkiller, chipAspirin, chipSulfa, chipCephalosporin;
    private ChipGroup chipGroupCustomAllergies;
    private Button btnSavePatient;

    private AppPrefs appPrefs;
    private SmartMedApiClient apiClient;
    private final List<String> customAllergies = new ArrayList<>();
    private boolean isSaving = false;
    private boolean syncedOnce = false;
    private boolean hasUnsavedChanges = false;
    private boolean suppressDirtyTracking = false;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_add_patient);

        appPrefs = new AppPrefs(this);
        apiClient = new SmartMedApiClient(this);

        etPatientName = findViewById(R.id.et_patient_name);
        etPatientAge = findViewById(R.id.et_patient_age);
        etCustomAllergy = findViewById(R.id.et_custom_allergy);
        etCaregiverPhone = findViewById(R.id.et_caregiver_phone);
        etPharmacistPhone = findViewById(R.id.et_pharmacist_phone);
        etPatientNotes = findViewById(R.id.et_patient_notes);

        rgGender = findViewById(R.id.rg_gender);
        rbMale = findViewById(R.id.rb_male);
        rbFemale = findViewById(R.id.rb_female);
        rbOther = findViewById(R.id.rb_other);

        chipPenicillin = findViewById(R.id.chip_allergy_penicillin);
        chipPainkiller = findViewById(R.id.chip_allergy_painkiller);
        chipAspirin = findViewById(R.id.chip_allergy_aspirin);
        chipSulfa = findViewById(R.id.chip_allergy_sulfa);
        chipCephalosporin = findViewById(R.id.chip_allergy_cephalosporin);
        chipGroupCustomAllergies = findViewById(R.id.chip_group_custom_allergies);

        Button btnAddCustomAllergy = findViewById(R.id.btn_add_custom_allergy);
        btnSavePatient = findViewById(R.id.btn_save_patient);
        Button btnCancel = findViewById(R.id.btn_cancel);

        populateUiFromPrefs();
        attachDirtyTrackingListeners();

        btnAddCustomAllergy.setOnClickListener(v -> addCustomAllergyFromInput());
        btnSavePatient.setOnClickListener(v -> savePatientData());
        btnCancel.setOnClickListener(v -> finish());
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (!syncedOnce && !hasUnsavedChanges) {
            syncProfileFromCloud();
        }
    }

    private void syncProfileFromCloud() {
        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            return;
        }
        apiClient.getProfile(serverUrl, new SmartMedApiClient.ProfileCallback() {
            @Override
            public void onSuccess(ProfileDto profile) {
                syncedOnce = true;
                if (isFinishing() || isDestroyed() || hasUnsavedChanges) {
                    return;
                }
                appPrefs.applyProfile(profile);
                populateUiFromPrefs();
            }

            @Override
            public void onError(String error) {
                // 保持本機欄位值即可
            }
        });
    }

    private void attachDirtyTrackingListeners() {
        TextWatcher dirtyWatcher = new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {}

            @Override
            public void afterTextChanged(Editable s) {
                if (!suppressDirtyTracking) {
                    hasUnsavedChanges = true;
                }
            }
        };
        etPatientName.addTextChangedListener(dirtyWatcher);
        etPatientAge.addTextChangedListener(dirtyWatcher);
        etCaregiverPhone.addTextChangedListener(dirtyWatcher);
        etPharmacistPhone.addTextChangedListener(dirtyWatcher);
        etPatientNotes.addTextChangedListener(dirtyWatcher);
        rgGender.setOnCheckedChangeListener((group, checkedId) -> {
            if (!suppressDirtyTracking) {
                hasUnsavedChanges = true;
            }
        });
        Chip[] presetChips = {chipPenicillin, chipPainkiller, chipAspirin, chipSulfa, chipCephalosporin};
        for (Chip chip : presetChips) {
            chip.setOnCheckedChangeListener((buttonView, isChecked) -> {
                if (!suppressDirtyTracking) {
                    hasUnsavedChanges = true;
                }
            });
        }
    }

    private void populateUiFromPrefs() {
        suppressDirtyTracking = true;
        try {
            etPatientName.setText(appPrefs.getElderName());

            Integer age = appPrefs.getElderAge();
            etPatientAge.setText(age != null && age >= 0 ? String.valueOf(age) : "");

            String gender = appPrefs.getElderGender();
            if ("女".equals(gender)) {
                rbFemale.setChecked(true);
            } else if ("其他".equals(gender)) {
                rbOther.setChecked(true);
            } else {
                rbMale.setChecked(true);
            }

            etCaregiverPhone.setText(appPrefs.getCaregiverPhone());
            etPharmacistPhone.setText(appPrefs.getPharmacistPhone());
            etPatientNotes.setText(appPrefs.getElderNotes());

            chipPenicillin.setChecked(false);
            chipPainkiller.setChecked(false);
            chipAspirin.setChecked(false);
            chipSulfa.setChecked(false);
            chipCephalosporin.setChecked(false);
            customAllergies.clear();

            List<String> savedAllergies = appPrefs.getAllergies();
            for (String tag : savedAllergies) {
                if (TextUtils.isEmpty(tag)) continue;
                String upper = tag.trim().toUpperCase(Locale.ROOT);
                if (ALLERGY_PENICILLIN.equals(upper)) {
                    chipPenicillin.setChecked(true);
                } else if (ALLERGY_PAIN_RELIEVER.equals(upper)) {
                    chipPainkiller.setChecked(true);
                } else if (ALLERGY_ASPIRIN.equals(upper)) {
                    chipAspirin.setChecked(true);
                } else if (ALLERGY_SULFA.equals(upper)) {
                    chipSulfa.setChecked(true);
                } else if (ALLERGY_CEPHALOSPORIN.equals(upper)) {
                    chipCephalosporin.setChecked(true);
                } else if (!customAllergies.contains(tag.trim())) {
                    customAllergies.add(tag.trim());
                }
            }
            renderCustomAllergyChips();
        } finally {
            suppressDirtyTracking = false;
        }
    }

    private void addCustomAllergyFromInput() {
        String raw = etCustomAllergy.getText().toString().trim();
        if (raw.isEmpty()) {
            return;
        }
        if (!customAllergies.contains(raw)) {
            customAllergies.add(raw);
            hasUnsavedChanges = true;
            renderCustomAllergyChips();
        }
        etCustomAllergy.setText("");
    }

    private void renderCustomAllergyChips() {
        chipGroupCustomAllergies.removeAllViews();
        for (String item : customAllergies) {
            Chip chip = new Chip(this);
            chip.setText(DisplayTextSanitizer.formatAllergyZh(item));
            chip.setCloseIconVisible(true);
            chip.setTextSize(16f);
            chip.setOnCloseIconClickListener(v -> {
                customAllergies.remove(item);
                hasUnsavedChanges = true;
                renderCustomAllergyChips();
            });
            chipGroupCustomAllergies.addView(chip);
        }
    }

    private List<String> collectSelectedAllergies() {
        Set<String> result = new LinkedHashSet<>();
        if (chipPenicillin.isChecked()) result.add(ALLERGY_PENICILLIN);
        if (chipPainkiller.isChecked()) result.add(ALLERGY_PAIN_RELIEVER);
        if (chipAspirin.isChecked()) result.add(ALLERGY_ASPIRIN);
        if (chipSulfa.isChecked()) result.add(ALLERGY_SULFA);
        if (chipCephalosporin.isChecked()) result.add(ALLERGY_CEPHALOSPORIN);
        result.addAll(customAllergies);
        return new ArrayList<>(result);
    }

    private void savePatientData() {
        if (isSaving) {
            return;
        }
        String name = etPatientName.getText().toString().trim();
        String ageText = etPatientAge.getText().toString().trim();
        String caregiverPhone = etCaregiverPhone.getText().toString().trim();
        String pharmacistPhone = etPharmacistPhone.getText().toString().trim();
        String notes = etPatientNotes.getText().toString().trim();

        if (TextUtils.isEmpty(name)) {
            etPatientName.setError("請輸入長輩稱呼");
            etPatientName.requestFocus();
            Toast.makeText(this, "請填寫長輩稱呼", Toast.LENGTH_SHORT).show();
            return;
        }

        Integer parsedAge = null;
        if (!ageText.isEmpty()) {
            try {
                int val = Integer.parseInt(ageText);
                if (val < 0 || val > 125) {
                    etPatientAge.setError("年齡需介於 0 至 125 歲");
                    etPatientAge.requestFocus();
                    return;
                }
                parsedAge = val;
            } catch (NumberFormatException e) {
                etPatientAge.setError("請輸入正確的整數年齡");
                etPatientAge.requestFocus();
                return;
            }
        }

        String gender;
        int checkedGenderId = rgGender.getCheckedRadioButtonId();
        if (checkedGenderId == R.id.rb_female) {
            gender = "女";
        } else if (checkedGenderId == R.id.rb_other) {
            gender = "其他";
        } else {
            gender = "男";
        }

        List<String> selectedAllergies = collectSelectedAllergies();

        appPrefs.setElderName(name);
        appPrefs.setElderGender(gender);
        appPrefs.setElderAge(parsedAge);
        appPrefs.setAllergies(selectedAllergies);
        appPrefs.setCaregiverPhone(caregiverPhone);
        appPrefs.setPharmacistPhone(pharmacistPhone);
        appPrefs.setElderNotes(notes);
        SmartMedWidgetProvider.updateAllWidgets(this);

        StringBuilder summary = new StringBuilder();
        summary.append("稱呼：").append(name).append("\n");
        summary.append("性別：").append(gender).append("\n");
        if (parsedAge != null) {
            summary.append("年齡：").append(parsedAge).append(" 歲\n");
        }
        if (!selectedAllergies.isEmpty()) {
            List<String> zhNames = new ArrayList<>();
            for (String tag : selectedAllergies) {
                zhNames.add(DisplayTextSanitizer.formatAllergyZh(tag));
            }
            summary.append("過敏藥物：").append(String.join("、", zhNames)).append("\n");
        }
        if (!caregiverPhone.isEmpty()) {
            summary.append("家人電話：").append(caregiverPhone).append("\n");
        }
        if (!pharmacistPhone.isEmpty()) {
            summary.append("藥師電話：").append(pharmacistPhone).append("\n");
        }

        String serverUrl = appPrefs.getServerUrl();
        if (!AppPrefs.isValidHttpUrl(serverUrl)) {
            showSavedDialog("已儲存於本機", "已將長輩資料存於這支手機（尚未設定雲端位址，暫未同步）：\n\n" + summary);
            return;
        }

        isSaving = true;
        btnSavePatient.setEnabled(false);
        btnSavePatient.setText("儲存並同步中...");

        apiClient.updateProfile(serverUrl, appPrefs.buildProfileUpdateRequest(),
                new SmartMedApiClient.ProfileCallback() {
                    @Override
                    public void onSuccess(ProfileDto profile) {
                        if (isFinishing() || isDestroyed()) {
                            return;
                        }
                        isSaving = false;
                        btnSavePatient.setEnabled(true);
                        btnSavePatient.setText("儲存長輩資料");
                        appPrefs.applyProfile(profile);
                        showSavedDialog("個人資料已更新", "已成功儲存並同步長輩資料：\n\n" + summary);
                    }

                    @Override
                    public void onError(String error) {
                        if (isFinishing() || isDestroyed()) {
                            return;
                        }
                        isSaving = false;
                        btnSavePatient.setEnabled(true);
                        btnSavePatient.setText("儲存長輩資料");
                        showSavedDialog(
                                "已先儲存於本機",
                                "長輩資料已先存於這支手機，雲端同步未完成（"
                                        + DisplayTextSanitizer.sanitize(error)
                                        + "）：\n\n" + summary
                        );
                    }
                });
    }

    private void showSavedDialog(String title, String message) {
        if (isFinishing() || isDestroyed()) {
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle(title)
                .setMessage(message)
                .setPositiveButton("確定", (dialog, which) -> finish())
                .setCancelable(false)
                .show();
    }
}
