package com.example.smartmed;

import com.example.smartmed.model.MedItem;
import com.example.smartmed.model.PrescriptionCreateRequest;
import com.example.smartmed.model.PrescriptionRecord;
import com.example.smartmed.util.PrescriptionDateHelper;

import org.junit.Test;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

public class PrescriptionDateHelperTest {

    private static MedItem makeMed(String name, int days, String startDate, String endDate) {
        MedItem m = new MedItem();
        m.name = name;
        m.days = days;
        m.timesPerDay = 3;
        m.dosePerTime = 1.0;
        m.timing = "PC";
        m.startDate = startDate;
        m.endDate = endDate;
        return m;
    }

    @Test
    public void expiredPrescriptionResolvesToTodayWhenEnabled() {
        String today = "2026-12-28";
        List<MedItem> meds = Collections.singletonList(makeMed("VOREN 25MG", 3, "2024-05-01", "2024-05-03"));
        assertTrue(PrescriptionDateHelper.isPrescriptionExpired("2024-05-01", meds, today));
        assertEquals(today, PrescriptionDateHelper.resolveEffectiveStartDate("2024-05-01", meds, today, true));
        assertEquals("2024-05-01", PrescriptionDateHelper.resolveEffectiveStartDate("2024-05-01", meds, today, false));
    }

    @Test
    public void activePrescriptionIsNotExpired() {
        String today = "2026-12-28";
        List<MedItem> meds = Collections.singletonList(makeMed("PANADOL 500MG", 3, "2026-12-27", "2026-12-29"));
        assertFalse(PrescriptionDateHelper.isPrescriptionExpired("2026-12-27", meds, today));
        assertEquals("2026-12-27", PrescriptionDateHelper.resolveEffectiveStartDate("2026-12-27", meds, today, true));
    }

    @Test
    public void recordExpiredChecksAllMedsEndDates() {
        String today = "2026-12-28";

        PrescriptionRecord allExpired = new PrescriptionRecord();
        allExpired.visitDate = "2025-01-10";
        allExpired.startDate = "2025-01-10";
        allExpired.meds = Arrays.asList(
                makeMed("MED A", 3, "2025-01-10", "2025-01-12"),
                makeMed("MED B", 7, "2025-01-10", "2025-01-16")
        );
        assertTrue(PrescriptionDateHelper.isRecordExpired(allExpired, today));

        PrescriptionRecord mixedActive = new PrescriptionRecord();
        mixedActive.visitDate = "2026-12-20";
        mixedActive.startDate = "2026-12-20";
        mixedActive.meds = Arrays.asList(
                makeMed("MED A", 3, "2026-12-20", "2026-12-22"),
                makeMed("MED B", 14, "2026-12-20", "2027-01-02")
        );
        assertFalse(PrescriptionDateHelper.isRecordExpired(mixedActive, today));
    }

    @Test
    public void createRequestClearsOldMedDatesWhenStartingFromToday() {
        MedItem m = makeMed("AMOXICILLIN 500", 3, "2024-05-01", "2024-05-03");
        PrescriptionCreateRequest overridden = PrescriptionCreateRequest.fromMedItems(
                "舊診所", null, "2024-05-01", "2026-12-28", "", "", false, Collections.singletonList(m)
        );
        assertEquals(1, overridden.meds.size());
        assertNull(overridden.meds.get(0).startDate);
        assertNull(overridden.meds.get(0).endDate);

        PrescriptionCreateRequest kept = PrescriptionCreateRequest.fromMedItems(
                "舊診所", null, "2024-05-01", "2024-05-01", "", "", false, Collections.singletonList(m)
        );
        assertEquals("2024-05-01", kept.meds.get(0).startDate);
        assertEquals("2024-05-03", kept.meds.get(0).endDate);
    }
}
