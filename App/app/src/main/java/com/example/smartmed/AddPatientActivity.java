package com.example.smartmed;

import android.os.Bundle;
import android.text.TextUtils;
import android.widget.Button;
import android.widget.EditText;
import android.widget.RadioGroup;
import android.widget.Toast;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;

import com.example.smartmed.config.AppPrefs;

public class AddPatientActivity extends AppCompatActivity {

    private EditText etPatientName, etPatientAgeDob, etPatientId, etPatientPhone, etPatientNotes;
    private RadioGroup rgGender;
    private AppPrefs appPrefs;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_add_patient);
        appPrefs = new AppPrefs(this);

        // 綁定 UI 元件
        etPatientName = findViewById(R.id.et_patient_name);
        etPatientAgeDob = findViewById(R.id.et_patient_age_dob);
        etPatientId = findViewById(R.id.et_patient_id);
        etPatientPhone = findViewById(R.id.et_patient_phone);
        etPatientNotes = findViewById(R.id.et_patient_notes);
        rgGender = findViewById(R.id.rg_gender);

        String savedName = appPrefs.getElderName();
        if (!TextUtils.isEmpty(savedName)) {
            etPatientName.setText(savedName);
        }
        String savedNotes = appPrefs.getElderNotes();
        if (!TextUtils.isEmpty(savedNotes)) {
            etPatientNotes.setText(savedNotes);
        }

        Button btnSavePatient = findViewById(R.id.btn_save_patient);
        Button btnCancel = findViewById(R.id.btn_cancel);

        // 按鈕點擊監聽事件
        btnSavePatient.setOnClickListener(v -> savePatientData());
        btnCancel.setOnClickListener(v -> finish());
    }

    /**
     * 驗證輸入內容並儲存病患資料
     */
    private void savePatientData() {
        String name = etPatientName.getText().toString().trim();
        String ageDob = etPatientAgeDob.getText().toString().trim();
        String patientId = etPatientId.getText().toString().trim();
        String phone = etPatientPhone.getText().toString().trim();
        String notes = etPatientNotes.getText().toString().trim();

        // 驗證姓名是否填寫
        if (TextUtils.isEmpty(name)) {
            etPatientName.setError("請輸入病患姓名");
            etPatientName.requestFocus();
            Toast.makeText(this, "請填寫病患姓名", Toast.LENGTH_SHORT).show();
            return;
        }

        // 取得選擇的性別
        String gender;
        int checkedGenderId = rgGender.getCheckedRadioButtonId();
        if (checkedGenderId == R.id.rb_female) {
            gender = "女";
        } else if (checkedGenderId == R.id.rb_other) {
            gender = "其他";
        } else {
            gender = "男";
        }

        StringBuilder summary = new StringBuilder();
        summary.append("姓名：").append(name).append("\n");
        summary.append("性別：").append(gender).append("\n");
        if (!TextUtils.isEmpty(ageDob)) {
            summary.append("年齡/生日：").append(ageDob).append("\n");
        }
        if (!TextUtils.isEmpty(patientId)) {
            summary.append("病歷號：").append(patientId).append("\n");
        }
        if (!TextUtils.isEmpty(phone)) {
            summary.append("電話：").append(phone).append("\n");
        }
        if (!TextUtils.isEmpty(notes)) {
            summary.append("備註：").append(notes).append("\n");
        }

        appPrefs.setElderName(name);
        appPrefs.setElderNotes(notes);

        new AlertDialog.Builder(this)
                .setTitle("個人資料已更新")
                .setMessage("已成功儲存長輩資料：\n\n" + summary)
                .setPositiveButton("確定", (dialog, which) -> {
                    Toast.makeText(AddPatientActivity.this, "長輩資料已儲存", Toast.LENGTH_SHORT).show();
                    finish();
                })
                .setCancelable(false)
                .show();
    }
}