import { useEffect, useRef, useState } from 'react';
import { Camera, CameraOff } from 'lucide-react';

/**
 * WebcamCapture - Built-in device camera component using getUserMedia().
 *
 * Strictly uses the browser's webcam API (no external CCTV/RTSP/file upload).
 * Releases all active MediaStream tracks cleanly on Stop Camera or unmount.
 */
const STATUS_BADGE_MAP = {
  'Camera Off': 'badge-slate',
  'Requesting Permission': 'badge-amber',
  Live: 'badge-green',
  'Permission Denied': 'badge-red',
  'Camera Disconnected': 'badge-red',
  'Browser Not Supported': 'badge-red',
};

export default function WebcamCapture({
  disabled = false,
  disabledReason = '',
  actionLabel = 'Capture Frame',
  captureDisabled = false,
  onCaptureFrame,
  extraControls = null,
}) {
  const videoRef = useRef(null);
  const streamRef = useRef(null);

  const [status, setStatus] = useState(() => {
    if (
      typeof navigator === 'undefined' ||
      !navigator.mediaDevices ||
      !navigator.mediaDevices.getUserMedia
    ) {
      return 'Browser Not Supported';
    }
    return 'Camera Off';
  });
  const [errorMessage, setErrorMessage] = useState('');

  // Stop every active track so the device camera indicator light turns off cleanly
  const stopTracks = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => {
        track.onended = null;
        track.stop();
      });
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
  };

  // Ensure tracks always stop when the component unmounts or modal closes
  useEffect(() => {
    return () => {
      stopTracks();
    };
  }, []);

  // Stop camera automatically if parent disables webcam (e.g. consent unchecked)
  useEffect(() => {
    if (disabled && streamRef.current) {
      stopTracks();
      setStatus('Camera Off');
    }
  }, [disabled]);

  const handleStartCamera = async () => {
    setErrorMessage('');

    if (
      typeof navigator === 'undefined' ||
      !navigator.mediaDevices ||
      !navigator.mediaDevices.getUserMedia
    ) {
      setStatus('Browser Not Supported');
      setErrorMessage(
        'This browser does not support navigator.mediaDevices.getUserMedia(). Use a modern Chrome, Firefox, Edge, or Safari browser on localhost/HTTPS.'
      );
      return;
    }

    setStatus('Requesting Permission');
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user' },
      });

      streamRef.current = stream;

      const videoTracks = stream.getVideoTracks();
      if (videoTracks.length === 0) {
        stopTracks();
        setStatus('Camera Disconnected');
        setErrorMessage('No active video track found from the device camera.');
        return;
      }

      // Detect camera unplugging or OS revoking camera mid-session
      videoTracks.forEach((track) => {
        track.onended = () => {
          stopTracks();
          setStatus('Camera Disconnected');
          setErrorMessage(
            'Camera disconnected mid-session. Reconnect your webcam and click Start Camera again.'
          );
        };
      });

      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      setStatus('Live');
    } catch (err) {
      stopTracks();
      const name = err?.name || '';
      if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
        setStatus('Permission Denied');
        setErrorMessage(
          'Camera permission was denied. Allow webcam access in your browser address bar and try again.'
        );
      } else if (
        name === 'NotFoundError' ||
        name === 'DevicesNotFoundError' ||
        name === 'OverconstrainedError'
      ) {
        setStatus('Camera Disconnected');
        setErrorMessage(
          'No built-in camera was detected on this device. Connect a webcam or use Demo Simulation Mode in Settings.'
        );
      } else if (name === 'NotReadableError' || name === 'TrackStartError') {
        setStatus('Camera Disconnected');
        setErrorMessage(
          'Your camera is currently busy in another application (such as Zoom/Meet). Close it and retry.'
        );
      } else {
        setStatus('Camera Disconnected');
        setErrorMessage(
          err?.message || 'Unable to access the built-in camera.'
        );
      }
    }
  };

  const handleStopCamera = () => {
    stopTracks();
    setStatus('Camera Off');
    setErrorMessage('');
  };

  const handleCapture = () => {
    const video = videoRef.current;
    if (!video || status !== 'Live' || video.videoWidth === 0 || video.videoHeight === 0) {
      setErrorMessage('Camera feed is not ready yet. Wait a moment and try again.');
      return;
    }

    // Offscreen <canvas> captures a single JPEG/base64 frame on demand
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

    const jpegBase64 = canvas.toDataURL('image/jpeg', 0.9);
    if (onCaptureFrame) {
      onCaptureFrame(jpegBase64);
    }
  };

  const isLive = status === 'Live';
  const badgeClass = STATUS_BADGE_MAP[status] || 'badge-slate';

  return (
    <div>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: 10,
          gap: 10,
          flexWrap: 'wrap',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ fontSize: 12, fontWeight: 600, color: '#475569' }}>
            Camera Status:
          </span>
          <span className={`badge ${badgeClass}`}>{status}</span>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {!isLive ? (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={handleStartCamera}
              disabled={disabled || status === 'Requesting Permission'}
              title={disabled ? disabledReason : 'Start device webcam'}
            >
              <Camera size={14} />
              <span>Start Camera</span>
            </button>
          ) : (
            <>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={handleCapture}
                disabled={captureDisabled}
              >
                <Camera size={14} />
                <span>{actionLabel}</span>
              </button>
              <button
                type="button"
                className="btn btn-danger btn-sm"
                onClick={handleStopCamera}
              >
                <CameraOff size={14} />
                <span>Stop Camera</span>
              </button>
            </>
          )}
          {extraControls}
        </div>
      </div>

      {disabled && disabledReason && (
        <div className="alert alert-warning" style={{ marginBottom: 10 }}>
          {disabledReason}
        </div>
      )}

      {errorMessage && (
        <div className="alert alert-error" style={{ marginBottom: 10 }}>
          {errorMessage}
        </div>
      )}

      <div className="webcam-box">
        <video
          ref={videoRef}
          autoPlay
          playsInline
          muted
          style={{ display: isLive ? 'block' : 'none' }}
        />
        {!isLive && (
          <div className="webcam-placeholder">
            <CameraOff size={28} style={{ marginBottom: 8, opacity: 0.75 }} />
            <div>
              {status === 'Requesting Permission'
                ? 'Waiting for browser camera permission...'
                : 'Built-in webcam is off. Click "Start Camera" when ready.'}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
