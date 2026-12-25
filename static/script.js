document.addEventListener("DOMContentLoaded", () => {
    const video = document.getElementById("camera-feed");
    const imagePreview = document.getElementById("image-preview");
    const scanButton = document.getElementById("scan-button");
    const uploadButton = document.getElementById("upload-button");
    const clearUploadButton = document.getElementById("clear-upload-button");
    const fileInput = document.getElementById("file-input");
    const languageSelect = document.getElementById("language-select");
    const statusPill = document.getElementById("status-pill");
    const extractedText = document.getElementById("extracted-text");
    const ocrMeta = document.getElementById("ocr-meta");
    const audioMeta = document.getElementById("audio-meta");
    const audioPlayer = document.getElementById("audio-player");
    const speakButton = document.getElementById("speak-button");
    const conversationThread = document.getElementById("conversation-thread");
    const suggestedQuestions = document.getElementById("suggested-questions");
    const chatForm = document.getElementById("chat-form");
    const chatInput = document.getElementById("chat-input");
    const chatSubmit = document.getElementById("chat-submit");
    const voiceInputButton = document.getElementById("voice-input-button");
    const voiceInputMeta = document.getElementById("voice-input-meta");
    const historyList = document.getElementById("history-list");

    const HISTORY_COOKIE = "mednizer_history";
    const HISTORY_LIMIT = 6;
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

    let uploadedImageData = null;
    let currentOcrDocument = null;
    let currentMedicationProfile = null;
    let conversationHistory = [];
    let recognition = null;
    let isListening = false;

    const setStatus = (message, tone = "neutral") => {
        statusPill.textContent = message;
        statusPill.dataset.tone = tone;
    };

    const setOcrMeta = (documentData) => {
        if (!documentData) {
            ocrMeta.textContent = "";
            return;
        }

        const parts = [];
        if (documentData.line_count) {
            parts.push(`${documentData.line_count} lines read`);
        }
        if (typeof documentData.average_confidence === "number") {
            parts.push(`avg confidence ${(documentData.average_confidence * 100).toFixed(0)}%`);
        }
        if (documentData.scan_quality?.status === "needs_rescan") {
            parts.push("needs another scan");
        }
        ocrMeta.textContent = parts.join(" • ");
    };

    const clearAudio = () => {
        audioPlayer.pause();
        audioPlayer.hidden = true;
        audioPlayer.removeAttribute("src");
        audioPlayer.load();
        audioMeta.textContent = "";
        speakButton.hidden = true;
    };

    const setLatestAudio = (audio, audioError) => {
        if (audio && audio.audio_url) {
            audioPlayer.src = audio.audio_url;
            audioPlayer.hidden = false;
            speakButton.hidden = false;
            const meta = [];
            if (audio.model) {
                meta.push(audio.model);
            }
            if (audio.voice_id) {
                meta.push(audio.voice_id);
            }
            audioMeta.textContent = meta.join(" • ");
            return;
        }

        clearAudio();
        if (audioError) {
            audioMeta.textContent = audioError;
        }
    };

    const speak = () => {
        if (!audioPlayer.src) {
            setStatus("Voice audio is not ready yet.", "warning");
            return;
        }

        audioPlayer.currentTime = 0;
        audioPlayer.play().catch(() => {
            setStatus("Speech playback ran into a problem.", "warning");
        });
    };

    const renderMessage = (role, text) => {
        const bubble = document.createElement("div");
        bubble.className = `message-bubble ${role}`;
        bubble.textContent = text;
        conversationThread.appendChild(bubble);
        conversationThread.scrollTop = conversationThread.scrollHeight;
    };

    const resetConversation = () => {
        conversationThread.innerHTML = "";
        suggestedQuestions.innerHTML = "";
        conversationHistory = [];
        chatInput.value = "";
        chatInput.disabled = true;
        chatSubmit.disabled = true;
        voiceInputButton.disabled = true;
        voiceInputMeta.textContent = recognition ? "" : "Voice question input is not available in this browser.";
    };

    const enableChat = (enabled) => {
        chatInput.disabled = !enabled;
        chatSubmit.disabled = !enabled;
        voiceInputButton.disabled = !enabled || !recognition;
        if (!enabled && isListening) {
            recognition.stop();
        }
    };

    const renderSuggestedQuestions = (questions) => {
        suggestedQuestions.innerHTML = "";
        (questions || []).slice(0, 4).forEach((question) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "question-chip";
            button.textContent = question;
            button.addEventListener("click", () => {
                chatInput.value = question;
                chatForm.requestSubmit();
            });
            suggestedQuestions.appendChild(button);
        });
    };

    const formatHistoryTimestamp = (isoString) => {
        const date = new Date(isoString);
        if (Number.isNaN(date.getTime())) {
            return "";
        }
        return date.toLocaleString();
    };

    const getCookie = (name) => {
        const prefix = `${name}=`;
        const entry = document.cookie.split("; ").find((item) => item.startsWith(prefix));
        return entry ? decodeURIComponent(entry.slice(prefix.length)) : null;
    };

    const setCookie = (name, value, days = 180) => {
        const maxAge = days * 24 * 60 * 60;
        document.cookie = `${name}=${encodeURIComponent(value)}; path=/; max-age=${maxAge}; SameSite=Lax`;
    };

    const loadHistory = () => {
        try {
            return JSON.parse(getCookie(HISTORY_COOKIE) || "[]");
        } catch {
            return [];
        }
    };

    const saveHistory = (entries) => {
        setCookie(HISTORY_COOKIE, JSON.stringify(entries.slice(0, HISTORY_LIMIT)));
    };

    const renderHistory = () => {
        const entries = loadHistory();
        historyList.innerHTML = "";

        if (!entries.length) {
            const empty = document.createElement("p");
            empty.className = "history-empty";
            empty.textContent = "No medication scans saved yet.";
            historyList.appendChild(empty);
            return;
        }

        entries.forEach((entry) => {
            const card = document.createElement("article");
            card.className = "history-entry";

            const title = document.createElement("h3");
            title.textContent = entry.medicationName || "Unknown medication";
            card.appendChild(title);

            const meta = document.createElement("p");
            meta.className = "history-entry-meta";
            meta.textContent = formatHistoryTimestamp(entry.timestamp);
            card.appendChild(meta);

            const summary = document.createElement("p");
            summary.className = "history-entry-summary";
            summary.textContent = entry.tldr;
            card.appendChild(summary);

            historyList.appendChild(card);
        });
    };

    const addHistoryEntry = (profile, ocrDocument) => {
        if (!profile || profile.needs_rescan) {
            return;
        }

        const entries = loadHistory();
        const medicationName =
            profile.medication_name ||
            ocrDocument?.candidate_fields?.medication_name_candidate ||
            "Unknown medication";
        const nextEntry = {
            medicationName,
            tldr: profile.tldr || "Medication discussed in Mednizer.",
            timestamp: new Date().toISOString(),
        };

        const filtered = entries.filter((entry) => entry.medicationName !== medicationName);
        filtered.unshift(nextEntry);
        saveHistory(filtered);
        renderHistory();
    };

    const setVoiceInputMeta = (message) => {
        voiceInputMeta.textContent = message;
    };

    const setupSpeechRecognition = () => {
        if (!SpeechRecognition) {
            voiceInputButton.hidden = true;
            setVoiceInputMeta("Voice question input is not available in this browser.");
            return;
        }

        recognition = new SpeechRecognition();
        recognition.lang = "en-US";
        recognition.interimResults = true;
        recognition.continuous = false;

        recognition.onstart = () => {
            isListening = true;
            voiceInputButton.textContent = "Listening…";
            setVoiceInputMeta("Speak your medication question now.");
            setStatus("Listening for your question…", "loading");
        };

        recognition.onresult = (event) => {
            let transcript = "";
            for (let index = event.resultIndex; index < event.results.length; index += 1) {
                transcript += event.results[index][0].transcript;
            }
            chatInput.value = transcript.trim();
            setVoiceInputMeta("Voice captured. Review the text and ask when ready.");
        };

        recognition.onerror = () => {
            setVoiceInputMeta("Voice input ran into a problem. You can still type your question.");
            setStatus("Voice input had a problem.", "warning");
        };

        recognition.onend = () => {
            isListening = false;
            voiceInputButton.textContent = "Speak question";
            if (!chatInput.disabled) {
                setStatus("Medication ready to discuss.", "ready");
            }
        };
    };

    const showUploadedPreview = (dataUrl) => {
        uploadedImageData = dataUrl;
        imagePreview.src = dataUrl;
        imagePreview.hidden = false;
        video.hidden = true;
        clearUploadButton.hidden = false;
        scanButton.disabled = false;
        scanButton.textContent = "Analyze uploaded photo";
        setStatus("Photo ready to analyze.", "ready");
    };

    const clearUploadedPreview = () => {
        uploadedImageData = null;
        imagePreview.hidden = true;
        imagePreview.removeAttribute("src");
        video.hidden = false;
        clearUploadButton.hidden = true;
        scanButton.textContent = "Analyze live camera";
        fileInput.value = "";
    };

    const captureVideoFrame = () => {
        if (!video.srcObject || !video.videoWidth || !video.videoHeight) {
            throw new Error("The live camera is not ready yet.");
        }

        const canvas = document.createElement("canvas");
        canvas.width = video.videoWidth;
        canvas.height = video.videoHeight;
        const context = canvas.getContext("2d");
        context.drawImage(video, 0, 0, canvas.width, canvas.height);
        return canvas.toDataURL("image/jpeg", 0.92);
    };

    const analyzeImage = async (imageData) => {
        scanButton.disabled = true;
        uploadButton.disabled = true;
        extractedText.textContent = "Reading the label…";
        setOcrMeta(null);
        clearAudio();
        resetConversation();
        renderMessage("assistant", "I’m taking a careful look at the label now.");
        setStatus("Analyzing image…", "loading");

        try {
            const response = await fetch("/process-image", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    image: imageData,
                    language: languageSelect.value,
                }),
            });

            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || "The image could not be processed.");
            }

            currentOcrDocument = data.ocr_document;
            currentMedicationProfile = data.medication_profile;
            extractedText.textContent = data.extracted_text || "No text detected.";
            setOcrMeta(data.ocr_document);
            conversationThread.innerHTML = "";
            renderMessage("assistant", data.assistant_message);
            conversationHistory.push({ role: "assistant", content: data.assistant_message });
            renderSuggestedQuestions(data.medication_profile?.suggested_questions);
            setLatestAudio(data.audio, data.audio_error);

            if (data.medication_profile?.needs_rescan) {
                enableChat(false);
                setStatus("Try another angle or move closer.", "warning");
            } else {
                enableChat(true);
                recognition && (recognition.lang = languageSelect.value === "Spanish" ? "es-ES" : languageSelect.value === "French" ? "fr-FR" : languageSelect.value === "Mandarin Chinese" ? "zh-CN" : languageSelect.value === "Cantonese" ? "zh-HK" : "en-US");
                setVoiceInputMeta(recognition ? "You can type or speak a follow-up question." : voiceInputMeta.textContent);
                addHistoryEntry(data.medication_profile, data.ocr_document);
                setStatus("Medication ready to discuss.", "ready");
            }

            if (data.audio && data.audio.audio_url) {
                speak();
            }
        } catch (error) {
            extractedText.textContent = "No readable label text yet.";
            setOcrMeta(null);
            clearAudio();
            resetConversation();
            renderMessage("assistant", error.message || "I couldn't understand that image. Please try again.");
            setStatus("Try another photo.", "warning");
        } finally {
            scanButton.disabled = false;
            uploadButton.disabled = false;
        }
    };

    const askQuestion = async (question) => {
        chatSubmit.disabled = true;
        chatInput.disabled = true;
        renderMessage("user", question);
        conversationHistory.push({ role: "user", content: question });
        chatInput.value = "";
        setStatus("Thinking through your question…", "loading");

        try {
            const response = await fetch("/medication-chat", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    question,
                    language: languageSelect.value,
                    ocr_document: currentOcrDocument,
                    medication_profile: currentMedicationProfile,
                    conversation_history: conversationHistory,
                }),
            });

            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || "I couldn't answer that question.");
            }

            renderMessage("assistant", data.answer);
            conversationHistory.push({ role: "assistant", content: data.answer });
            setLatestAudio(data.audio, data.audio_error);
            setStatus("Answer ready.", "ready");
            if (data.audio && data.audio.audio_url) {
                speak();
            }
        } catch (error) {
            renderMessage("assistant", error.message || "I couldn't answer that just now. Please try again.");
            setStatus("Question could not be completed.", "warning");
        } finally {
            enableChat(true);
        }
    };

    const startCamera = async () => {
        if (!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)) {
            setStatus("Camera unavailable in this browser.", "warning");
            scanButton.disabled = true;
            return;
        }

        try {
            const stream = await navigator.mediaDevices.getUserMedia({
                video: { facingMode: "environment" },
                audio: false,
            });
            video.srcObject = stream;
            scanButton.disabled = false;
            setStatus("Camera ready.", "ready");
        } catch (error) {
            scanButton.disabled = true;
            setStatus("Camera blocked. Upload a photo instead.", "warning");
            resetConversation();
            renderMessage("assistant", "Camera access was not available, but you can still choose a medication photo.");
        }
    };

    scanButton.addEventListener("click", async () => {
        try {
            const imageData = uploadedImageData || captureVideoFrame();
            await analyzeImage(imageData);
        } catch (error) {
            setStatus("The image is not ready yet.", "warning");
            resetConversation();
            renderMessage("assistant", error.message || "Please wait for the camera to finish loading.");
        }
    });

    uploadButton.addEventListener("click", () => fileInput.click());

    clearUploadButton.addEventListener("click", () => {
        clearUploadedPreview();
        setStatus(video.srcObject ? "Camera ready." : "Upload a photo to continue.", "ready");
    });

    fileInput.addEventListener("change", () => {
        const [file] = fileInput.files || [];
        if (!file) {
            return;
        }

        const reader = new FileReader();
        reader.onload = () => showUploadedPreview(reader.result);
        reader.onerror = () => {
            setStatus("That photo could not be opened.", "warning");
        };
        reader.readAsDataURL(file);
    });

    chatForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        const question = chatInput.value.trim();
        if (!question || !currentOcrDocument || !currentMedicationProfile || currentMedicationProfile.needs_rescan) {
            return;
        }
        await askQuestion(question);
    });

    voiceInputButton.addEventListener("click", () => {
        if (!recognition || chatInput.disabled) {
            return;
        }

        if (isListening) {
            recognition.stop();
            return;
        }

        chatInput.value = "";
        recognition.start();
    });

    speakButton.addEventListener("click", speak);

    renderHistory();
    setupSpeechRecognition();
    resetConversation();
    renderMessage("assistant", "Scan a medication label first, and then you can ask me anything about it.");
    startCamera();
});
