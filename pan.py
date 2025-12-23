import easyocr
import re
import json


class PanScanner:
    def __init__(self):
        self.reader = easyocr.Reader(["en"], gpu=True)

        # RegEx Patterns
        self.patterns = {
            "pan_no": r"[A-Z]{5}[0-9]{4}[A-Z]{1}",  # ABCDE1234F
            "dob": r"\d{2}/\d{2}/\d{4}",
        }

        # Indicators to calculate classification confidence
        self.identity_keywords = ["INCOME", "TAX", "DEPARTMENT", "GOVT", "INDIA"]
        self.brand_keywords = ["PERMANENT", "ACCOUNT", "NUMBER", "CARD", "PANN"]

    def _calculate_pan_probability(self, blob, fields):
        """Returns a percentage of how likely the document is a PAN card."""
        score = 0

        # 1. Identity Keywords (Max 30%)
        id_keys_found = sum(1 for k in self.identity_keywords if k in blob)
        score += min((id_keys_found / 3) * 30, 30)

        # 2. PAN Specific Keywords (Max 20%)
        brand_keys_found = sum(1 for k in self.brand_keywords if k in blob)
        score += min((brand_keys_found / 2) * 20, 20)

        # 3. Structural Regex: 10 digit Alphanumeric PAN found? (Max 40%)
        if fields.get("pan_number") != "Not Found":
            score += 40

        # 4. DOB presence (Max 10%)
        if fields.get("dob") != "Not Found":
            score += 10

        return round(score, 2)

    def _get_ocr_data(self, image_path):
        results = self.reader.readtext(image_path)
        extracted = []
        for bbox, text, prob in results:
            clean_text = text.strip().upper()
            confidence = round(float(prob), 4)

            # Filtering Rule: Min 30% confidence
            if confidence >= 0.30 and len(clean_text) > 1:
                extracted.append(
                    {
                        "text": clean_text,
                        "confidence": confidence,
                        "y": int(bbox[0][1]),
                        "x": int(bbox[0][0]),
                    }
                )
        return sorted(extracted, key=lambda d: d["y"])

    def _is_valid_name_block(self, text):
        combined_noise = self.identity_keywords + self.brand_keywords
        if any(n in text for n in combined_noise):
            return False
        if re.search(r"\d", text):
            return False
        return True

    def _extract_pan_details(self, data_list):
        texts = [d["text"] for d in data_list]
        blob = " ".join(texts)

        extracted = {
            "name": "Not Found",
            "father_name": "Not Found",
            "dob": "Not Found",
            "pan_number": "Not Found",
        }

        # 1. PAN Number Detection
        pan_match = re.search(self.patterns["pan_no"], blob)
        if pan_match:
            extracted["pan_number"] = pan_match.group()

        # 2. Date of Birth
        dob_match = re.search(self.patterns["dob"], blob)
        if dob_match:
            extracted["dob"] = dob_match.group()

        # 3. NAME LOGIC
        # Priority 1: Text after "NAME" keyword
        for i, text in enumerate(texts):
            if "NAME" in text or "CARDHOLDER NAME" in text:
                if i + 1 < len(texts) and self._is_valid_name_block(texts[i + 1]):
                    extracted["name"] = texts[i + 1]
                break

        # Priority 2: The line exactly after "INCOME TAX DEPARTMENT" header
        if extracted["name"] == "Not Found":
            for i, text in enumerate(texts):
                if "DEPARTMENT" in text and i + 1 < len(texts):
                    # In PAN, Name usually follows header lines
                    if self._is_valid_name_block(texts[i + 1]):
                        extracted["name"] = texts[i + 1]
                        break

        # 4. FATHER'S NAME LOGIC
        for i, text in enumerate(texts):
            if "FATHER" in text:
                # Some cards have 'FATHER'S NAME' label, value on same line or next line
                val = text.split("NAME")[-1].strip(": ").strip()
                if val and self._is_valid_name_block(val):
                    extracted["father_name"] = val
                elif i + 1 < len(texts) and self._is_valid_name_block(texts[i + 1]):
                    extracted["father_name"] = texts[i + 1]
                break

        # 5. Calculation of Confidence Score
        score = self._calculate_pan_probability(blob, extracted)
        extracted["overall_document_score"] = f"{score}%"

        return extracted

    def process_document(self, images):
        if isinstance(images, str):
            images = [images]

        final_summary = {}
        all_raw_data = []
        highest_conf = 0

        for img_path in images:
            raw_data = self._get_ocr_data(img_path)
            parsed_data = self._extract_pan_details(raw_data)

            score_float = float(parsed_data["overall_document_score"].strip("%"))
            if score_float > highest_conf:
                highest_conf = score_float

            all_raw_data.append({"image": img_path, "raw_ocr": raw_data})
            for key, value in parsed_data.items():
                if value != "Not Found":
                    final_summary[key] = value

        # Ensure defaults
        default_keys = [
            "name",
            "father_name",
            "dob",
            "pan_number",
            "overall_document_score",
        ]
        for key in default_keys:
            if key not in final_summary:
                final_summary[key] = "Not Found"

        final_summary["overall_document_score"] = f"{highest_conf}%"

        output = {
            "status": "success",
            "document_type": "PAN_CARD",
            "basic_details": final_summary,
            "debug_log": all_raw_data,
        }
        return json.dumps(output, indent=4)


if __name__ == "__main__":
    scanner = PanScanner()
    # Image of the PAN Card front
    paths = ["pan.png"]
    print(scanner.process_document(paths))
