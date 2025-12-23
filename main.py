import easyocr
import re
import json


class AadhaarScanner:
    def __init__(self):
        print("Initializing Aadhaar Engine...")
        self.reader = easyocr.Reader(["en"], gpu=False)

        # RegEx Patterns
        self.patterns = {
            "aadhaar": r"\d{4}\s?\d{4}\s?\d{4}",
            "dob": r"\d{2}/\d{2}/\d{4}",
            "pincode": r"\b\d{6}\b",
            "father_label": r"(S/O|D/O|W/O|SIO|DIO|C/O)[:\s]*",
        }

        # Indicators to calculate classification confidence
        self.identity_keywords = [
            "GOVERNMENT",
            "INDIA",
            "UNIQUE",
            "IDENTIFICATION",
            "AUTHORITY",
        ]
        self.brand_keywords = ["AADHAAR", "VID", "AADHAR", "MERA", "PEHCHAN"]

    def _calculate_aadhaar_probability(self, blob, fields):
        """Returns a percentage of how likely the document is an Aadhaar card."""
        score = 0

        # 1. Identity Keywords (Max 25%)
        id_keys_found = sum(1 for k in self.identity_keywords if k in blob)
        score += min((id_keys_found / 3) * 25, 25)

        # 2. Aadhaar Brand Keywords (Max 20%)
        brand_keys_found = sum(1 for k in self.brand_keywords if k in blob)
        score += min((brand_keys_found / 2) * 20, 20)

        # 3. Structural Regex: 12 digit number found? (Max 30%)
        if fields.get("aadhaar_number") != "Not Found":
            score += 30

        # 4. Demographic logic: DOB or Gender or Address (Max 25%)
        demographic_score = 0
        if fields.get("dob") != "Not Found":
            demographic_score += 10
        if fields.get("gender") != "Not Found":
            demographic_score += 10
        if fields.get("address") != "Not Found":
            demographic_score += 5
        score += min(demographic_score, 25)

        return round(score, 2)

    def _get_ocr_data(self, image_path):
        results = self.reader.readtext(image_path)
        extracted = []
        for bbox, text, prob in results:
            clean_text = text.strip().upper()
            confidence = round(float(prob), 4)

            # Accept data with 0.30 confidence or higher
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
        # Ignore text if it contains Aadhaar branding or gender
        combined_noise = (
            self.identity_keywords
            + self.brand_keywords
            + ["MALE", "FEMALE", "BIRTH", "DOB", "YEAR"]
        )
        if any(n in text for n in combined_noise):
            return False
        if re.search(r"\d", text):
            return False
        return True

    def _extract_aadhaar_details(self, data_list):
        texts = [d["text"] for d in data_list]
        blob = " ".join(texts)

        extracted = {
            "name": "Not Found",
            "father_name": "Not Found",
            "dob": "Not Found",
            "gender": "Not Found",
            "aadhaar_number": "Not Found",
            "address": "Not Found",
            "pincode": "Not Found",
        }

        # 1. Regex Basic Extraction
        uid_match = re.search(self.patterns["aadhaar"], blob)
        if uid_match:
            extracted["aadhaar_number"] = uid_match.group()

        dob_match = re.search(self.patterns["dob"], blob)
        if dob_match:
            extracted["dob"] = dob_match.group()

        if "FEMALE" in blob:
            extracted["gender"] = "FEMALE"
        elif "MALE" in blob:
            extracted["gender"] = "MALE"

        pin_match = re.search(self.patterns["pincode"], blob)
        if pin_match:
            extracted["pincode"] = pin_match.group()

        # 2. NAME EXTRACTION
        for i, text in enumerate(texts):
            if "NAME" in text:
                val = text.split("NAME")[-1].strip(": ")
                if val and self._is_valid_name_block(val):
                    extracted["name"] = val
                elif i + 1 < len(texts) and self._is_valid_name_block(texts[i + 1]):
                    extracted["name"] = texts[i + 1]
                break

        if extracted["name"] == "Not Found":
            for i, text in enumerate(texts):
                if "GOVERNMENT OF INDIA" in text and i + 1 < len(texts):
                    extracted["name"] = texts[i + 1]
                    break

        # 3. FATHER NAME & ADDRESS
        for i, text in enumerate(texts):
            # Father Name
            match = re.search(self.patterns["father_label"], text)
            if match:
                raw = text[match.end() :].strip()
                if not raw and i + 1 < len(texts):
                    raw = texts[i + 1]
                extracted["father_name"] = raw.split(",")[0].strip()

            # Address Start
            if "ADDRESS" in text:
                start = text.split("ADDRESS")[-1].strip(": ")
                addr_blob = [start] if start else []
                addr_blob.extend(texts[i + 1 :])
                extracted["address"] = ", ".join(addr_blob)

        # 4. Calculation of confidence
        score = self._calculate_aadhaar_probability(blob, extracted)
        extracted["aadhaar_classification_confidence"] = f"{score}%"

        return extracted

    def process_document(self, images):
        if isinstance(images, str):
            images = [images]

        final_summary = {}
        all_raw_data = []

        for img_path in images:
            raw_data = self._get_ocr_data(img_path)
            parsed_data = self._extract_aadhaar_details(raw_data)

            # Keep track of the highest document probability seen

            parsed_data["aadhaar_classification_confidence"].strip("%")

            all_raw_data.append({"image": img_path, "raw_ocr": raw_data})
            for key, value in parsed_data.items():
                if value != "Not Found":
                    final_summary[key] = value

        # Final Formatting
        default_keys = [
            "name",
            "father_name",
            "dob",
            "gender",
            "aadhaar_number",
            "address",
            "pincode",
        ]
        for key in default_keys:
            if key not in final_summary:
                final_summary[key] = "Not Found"

        # Add Overall Class Score

        output = {
            "status": "success",
            "document_type": "AADHAAR_CARD",
            "basic_details": final_summary,
            "debug_log": all_raw_data,
        }
        return json.dumps(output, indent=4)


if __name__ == "__main__":
    scanner = AadhaarScanner()
    # Provide front/back image path
    paths = ["front.png", "back.png"]
    print(scanner.process_document(paths))
