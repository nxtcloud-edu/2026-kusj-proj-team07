
const courseForm = document.getElementById("courseForm");
const resultSection = document.getElementById("result");
const resultContent = document.getElementById("resultContent");
const recommendButton = document.getElementById("recommendButton");

// 나중에 AWS API Gateway의 Lambda 주소로 변경
const API_URL = "YOUR_API_GATEWAY_URL";

function getUserPreferences() {
    const activities = Array.from(
        document.querySelectorAll('input[name="activity"]:checked')
    ).map(item => item.value);

    return {
        region: document.getElementById("region").value.trim(),
        personality: document.querySelector(
            'input[name="personality"]:checked'
        ).value,
        mood: document.getElementById("mood").value,
        food: document.getElementById("food").value,
        budget: document.getElementById("budget").value,
        activities: activities
    };
}

// 안전하게 텍스트 표시
function createTextElement(tag, text, className = "") {
    const element = document.createElement(tag);
    element.textContent = text;

    if (className) {
        element.className = className;
    }

    return element;
}

// 외부 링크 표시
function createLink(text, url) {
    const link = document.createElement("a");

    link.textContent = text;
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";

    return link;
}

// 추천 결과 표시
function displayRecommendation(data) {
    resultContent.replaceChildren();

    const recommendation = data.recommendation;
    const links = data.links;

    resultContent.appendChild(
        createTextElement("h3", "💕 AI 맞춤 데이트 코스")
    );

    const recommendationText = createTextElement(
        "p",
        recommendation
    );

    resultContent.appendChild(recommendationText);

    // 장소 및 일정 링크
    const linkSection = document.createElement("div");
    linkSection.className = "recommendation-links";

    linkSection.appendChild(
        createTextElement("h3", "🔗 관련 정보 바로가기")
    );

    if (links.google_maps) {
        linkSection.appendChild(
            createLink("📍 Google 지도에서 장소 찾기", links.google_maps)
        );
    }

    if (links.place_search) {
        linkSection.appendChild(
            createLink("🍽️ 주변 맛집 및 카페 검색", links.place_search)
        );
    }

    if (links.exhibition_search) {
        linkSection.appendChild(
            createLink("🎨 전시 일정 및 공식 정보 검색", links.exhibition_search)
        );
    }

    resultContent.appendChild(linkSection);

    resultSection.hidden = false;
    resultSection.scrollIntoView({ behavior: "smooth" });
}

// 추천 요청
courseForm.addEventListener("submit", async function(event) {
    event.preventDefault();

    const preferences = getUserPreferences();

    if (preferences.activities.length === 0) {
        alert("원하는 활동을 하나 이상 선택해 주세요!");
        return;
    }

    if (API_URL === "YOUR_API_GATEWAY_URL") {
        alert("아직 API Gateway 주소가 설정되지 않았습니다.");
        return;
    }

    recommendButton.disabled = true;
    recommendButton.textContent = "AI가 데이트 코스를 구성하고 있어요...";

    resultSection.hidden = false;
    resultContent.replaceChildren(
        createTextElement("p", "잠시만 기다려 주세요 💗")
    );

    try {
        const response = await fetch(API_URL, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(preferences)
        });

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || "추천 요청에 실패했습니다.");
        }

        displayRecommendation(data);

    } catch (error) {
        console.error("추천 요청 오류:", error);

        resultContent.replaceChildren(
            createTextElement(
                "p",
                error.message || "추천 코스를 불러오지 못했어요."
            )
        );

    } finally {
        recommendButton.disabled = false;
        recommendButton.textContent = "나만의 데이트 코스 추천받기 💗";
    }
});
