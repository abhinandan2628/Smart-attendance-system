import { useState } from 'react';
import { CheckCircle2, ShieldCheck, Trash2, X } from 'lucide-react';
import {
  createIdempotencyKey,
  deleteStudentBiometrics,
  enrollStudentFace,
  formatLocalDateTime,
} from '../api';
import WebcamCapture from './WebcamCapture';

const POSE_STEPS = [
  {
    key: 'front',
    label: 'Front Face',
    instruction: 'Look straight at the camera with clear front lighting.',
    required: true,
  },
  {
    key: 'left',
    label: 'Left Side Face',
    instruction: 'Turn your head slightly to the left (about 20°–35°).',
    required: true,
  },
  {
    key: 'right',
    label: 'Right Side Face',
    instruction: 'Turn your head slightly to the right (about 20°–35°).',
    required: true,
  },
  {
    key: 'extra_1',
    label: 'Extra Angle #4 (Optional)',
    instruction: 'Optional: capture one extra natural front/angled frame.',
    required: false,
  },
  {
    key: 'extra_2',
    label: 'Extra Angle #5 (Optional)',
    instruction: 'Optional: capture one more frame in slightly different lighting.',
    required: false,
  },
];

export default function EnrollModal({ student, onClose, onUpdated }) {
  const [consentGiven, setConsentGiven] = useState(Boolean(student.consent_given));
  // Store captured base64 frames keyed by pose: { front: '...', left: '...', right: '...' }
  const [poseFrames, setPoseFrames] = useState({});
  const [activePoseKey, setActivePoseKey] = useState('front');
  const [submitting, setSubmitting] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState('');
  const [successMsg, setSuccessMsg] = useState('');

  const activePose =
    POSE_STEPS.find((step) => step.key === activePoseKey) || POSE_STEPS[0];

  const capturedEntries = POSE_STEPS.filter((step) => Boolean(poseFrames[step.key]));
  const missingRequired = POSE_STEPS.filter(
    (step) => step.required && !poseFrames[step.key]
  );

  const handleCaptureFrame = (jpegBase64) => {
    setError('');
    setSuccessMsg('');

    const updated = { ...poseFrames, [activePoseKey]: jpegBase64 };
    setPoseFrames(updated);

    // Advance automatically to the next uncaptured required pose (or next optional slot)
    const nextUncaptured =
      POSE_STEPS.find((step) => step.required && !updated[step.key]) ||
      POSE_STEPS.find((step) => !updated[step.key]);
    if (nextUncaptured) {
      setActivePoseKey(nextUncaptured.key);
    }
  };

  const handleClearPose = (poseKey) => {
    setPoseFrames((prev) => {
      const copy = { ...prev };
      delete copy[poseKey];
      return copy;
    });
    setActivePoseKey(poseKey);
  };

  const handleEnrollSubmit = async () => {
    setError('');
    setSuccessMsg('');

    if (!consentGiven) {
      setError('Please tick the student biometric consent checkbox first.');
      return;
    }
    if (missingRequired.length > 0) {
      setError(
        `Please capture all 3 required poses first: ${missingRequired
          .map((s) => s.label)
          .join(', ')}.`
      );
      return;
    }

    const orderedSteps = POSE_STEPS.filter((step) => Boolean(poseFrames[step.key]));
    const frames = orderedSteps.map((step) => poseFrames[step.key]);
    const pose_labels = orderedSteps.map((step) => step.label);

    setSubmitting(true);
    try {
      const res = await enrollStudentFace(
        student.id,
        {
          consent_given: true,
          frames,
          pose_labels,
        },
        createIdempotencyKey()
      );
      setSuccessMsg(res.message);
      setPoseFrames({});
      setActivePoseKey('front');
      if (onUpdated) onUpdated(res.student);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const handleDeleteBiometrics = async () => {
    if (
      !window.confirm(
        `Permanently delete stored facial biometric data for ${student.full_name}?`
      )
    ) {
      return;
    }

    setDeleting(true);
    setError('');
    setSuccessMsg('');
    try {
      const res = await deleteStudentBiometrics(student.id);
      setConsentGiven(false);
      setPoseFrames({});
      setActivePoseKey('front');
      setSuccessMsg(res.message);
      if (onUpdated) onUpdated(res.student);
    } catch (err) {
      setError(err.message);
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <div className="modal-card">
        <div className="modal-header">
          <div>
            <h3 style={{ margin: 0, fontSize: 17 }}>
              Face Enrollment — {student.full_name}
            </h3>
            <div style={{ fontSize: 12, color: '#64748b' }}>
              {student.student_id} | Roll {student.roll_number} |{' '}
              {student.class_name} - {student.section}
            </div>
          </div>
          <button type="button" className="btn btn-sm" onClick={onClose}>
            <X size={15} />
            <span>Close</span>
          </button>
        </div>

        {/* Saved Database Status Confirmation */}
        {student.is_enrolled && (
          <div className="alert alert-success" style={{ marginBottom: 12 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <CheckCircle2 size={16} />
              <span>
                <strong>Facial Biometrics Stored:</strong> {student.sample_count}{' '}
                face sample(s) saved in SQLite for{' '}
                <strong>
                  {student.class_name} - {student.section}
                </strong>
                {student.enrolled_at
                  ? ` (enrolled ${formatLocalDateTime(student.enrolled_at)})`
                  : ''}
                . Capturing new poses below will replace the existing template.
              </span>
            </div>
          </div>
        )}

        {/* Clear Biometric Privacy Notice */}
        <div className="alert alert-info">
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              fontWeight: 600,
              marginBottom: 4,
            }}
          >
            <ShieldCheck size={16} />
            <span>Biometric Data &amp; Consent Notice</span>
          </div>
          <div>
            We extract and store only mathematical facial feature vectors inside
            the local SQLite database for attendance matching within{' '}
            <strong>
              {student.class_name} - {student.section}
            </strong>
            . Raw camera images are discarded after processing, and you can
            permanently remove stored biometric data at any time using{' '}
            <strong>Delete Biometric Data</strong>.
          </div>
        </div>

        {/* Mandatory Consent Checkbox */}
        <label
          style={{
            display: 'flex',
            alignItems: 'flex-start',
            gap: 8,
            padding: '10px 12px',
            border: '1px solid #e2e8f0',
            borderRadius: 6,
            background: '#f8fafc',
            marginBottom: 14,
            cursor: 'pointer',
          }}
        >
          <input
            type="checkbox"
            checked={consentGiven}
            onChange={(e) => setConsentGiven(e.target.checked)}
            style={{ marginTop: 3 }}
          />
          <span style={{ fontSize: 13 }}>
            <strong>Consent Confirmed:</strong> The student understands what
            facial data is stored, agrees to biometric attendance verification,
            and knows their facial template can be deleted upon request.
          </span>
        </label>

        {error && <div className="alert alert-error">{error}</div>}
        {successMsg && <div className="alert alert-success">{successMsg}</div>}

        {/* Active Pose Prompt Banner */}
        <div
          style={{
            padding: '10px 12px',
            borderRadius: 6,
            border: '1px solid #99f6e4',
            background: '#f0fdfa',
            marginBottom: 12,
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 10,
            flexWrap: 'wrap',
          }}
        >
          <div>
            <div style={{ fontSize: 12, fontWeight: 700, color: '#0f766e' }}>
              ACTIVE POSE TARGET: {activePose.label.toUpperCase()}
            </div>
            <div style={{ fontSize: 13, color: '#0f172a' }}>
              {activePose.instruction}
            </div>
          </div>
          <span className="badge badge-slate">
            {capturedEntries.length} / 3–5 Captured
          </span>
        </div>

        <WebcamCapture
          disabled={!consentGiven}
          disabledReason="Tick the student consent checkbox above before starting the device webcam."
          actionLabel={`Capture ${activePose.label}`}
          captureDisabled={false}
          onCaptureFrame={handleCaptureFrame}
        />

        {/* Guided Pose Slots: Front, Left Side, Right Side (+ Optional 4 & 5) */}
        <div style={{ marginTop: 14 }}>
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              marginBottom: 8,
            }}
          >
            <strong style={{ fontSize: 13 }}>
              Guided Multi-Angle Capture (Front, Left Side &amp; Right Side Required)
            </strong>
            {capturedEntries.length > 0 && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  setPoseFrames({});
                  setActivePoseKey('front');
                }}
              >
                Clear All
              </button>
            )}
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(122px, 1fr))',
              gap: 10,
            }}
          >
            {POSE_STEPS.map((step) => {
              const img = poseFrames[step.key];
              const isSelected = activePoseKey === step.key;
              return (
                <div
                  key={step.key}
                  style={{
                    border: isSelected
                      ? '2px solid #0f766e'
                      : '1px solid #e2e8f0',
                    borderRadius: 6,
                    padding: 8,
                    background: isSelected ? '#f0fdfa' : '#f8fafc',
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'space-between',
                    gap: 6,
                  }}
                >
                  <div>
                    <div
                      style={{
                        fontSize: 12,
                        fontWeight: 700,
                        color: '#0f172a',
                      }}
                    >
                      {step.label}
                    </div>
                    <div style={{ fontSize: 11, color: '#64748b' }}>
                      {step.required ? 'Required' : 'Optional'}
                    </div>
                  </div>

                  {img ? (
                    <img
                      src={img}
                      alt={step.label}
                      style={{
                        width: '100%',
                        height: 74,
                        objectFit: 'cover',
                        borderRadius: 4,
                        display: 'block',
                      }}
                    />
                  ) : (
                    <div
                      style={{
                        height: 74,
                        border: '1px dashed #cbd5e1',
                        borderRadius: 4,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        fontSize: 11,
                        color: '#64748b',
                        textAlign: 'center',
                        padding: 4,
                      }}
                    >
                      {isSelected ? 'Ready to capture' : 'Not captured'}
                    </div>
                  )}

                  <div style={{ display: 'flex', gap: 4 }}>
                    <button
                      type="button"
                      className={`btn btn-sm${isSelected ? ' btn-primary' : ''}`}
                      style={{ flex: 1, padding: '3px 6px', fontSize: 11 }}
                      onClick={() => setActivePoseKey(step.key)}
                    >
                      {img ? 'Retake' : isSelected ? 'Active' : 'Select'}
                    </button>
                    {img && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        style={{ padding: '3px 6px', fontSize: 11 }}
                        onClick={() => handleClearPose(step.key)}
                      >
                        ×
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Footer Actions */}
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 10,
            marginTop: 18,
            paddingTop: 14,
            borderTop: '1px solid #e2e8f0',
            flexWrap: 'wrap',
          }}
        >
          <div>
            {student.is_enrolled && (
              <button
                type="button"
                className="btn btn-danger"
                onClick={handleDeleteBiometrics}
                disabled={deleting || submitting}
              >
                <Trash2 size={15} />
                <span>
                  {deleting ? 'Deleting...' : 'Delete Biometric Data'}
                </span>
              </button>
            )}
          </div>

          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="btn" onClick={onClose}>
              Cancel
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleEnrollSubmit}
              disabled={
                !consentGiven || missingRequired.length > 0 || submitting
              }
            >
              {submitting
                ? 'Processing Frames...'
                : 'Save Face Enrollment'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
