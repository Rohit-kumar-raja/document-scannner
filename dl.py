import easyocr
import re
import json

class DLScanner:
    def __init__(self):
        print("Initializing Driving License Engine...")
        self.reader = easyocr.Reader(["en"], gpu=False)

        # RegEx Patterns
        self.patterns = {
            # Standard Indian DL: 2 Letters (State), 2 Digits (RTO), 4 Digits (Year), then digits.
            "dl_no": r"\b[A-Z]{2}[0-9]{2}[ -]?[0-9]{4}[ -]?[0-9]{7}\b", 
            "dob": r"\d{2}/\d{2}/\d{4}",
            "pincode": r"\b\d{6}\b",
            "father_label": r"(S/O|D/O|W/O|C/O|SIO|DIO|H/O)[:\s]*",
        }

        # Identity indicators for confidence scoring
        self.identity_keywords = ["DRIVING", "LICENCE", "LICENSE", "REPUBLIC", "INDIA", "TRANSPORT", "AUTHORITY"]
        self.validity_keywords = ["VALID", "UPTO", "VALIDITY", "NON-TRANSPORT", "NT", "LMV", "MCWG"]

    def _calculate_dl_probability(self, blob, fields):
        """Calculates percentage probability that the card is a Driving License."""
        score = 0
        
        # 1. Identity Keywords (Max 30%)
        id_keys_found = sum(1 for k in self.identity_keywords if k in blob)
        score += min((id_keys_found / 3) * 30, 30)
        
        # 2. DL Specific Indicators - Vehicle classes/validity (Max 20%)
        structural_keys = sum(1 for k in self.validity_keywords if k in blob)
        score += min((structural_keys / 2) * 20, 20)

        # 3. License Number Format Regex (Max 40%)
        if fields.get("dl_number") != "Not Found":
            score += 40
        
        # 4. Dates presence (DOB/Valid till) (Max 10%)
        if fields.get("dob") != "Not Found":
            score += 10

        return round(score, 2)

    def _get_ocr_data(self, image_path):
        results = self.reader.readtext(image_path)
        extracted = []
        for bbox, text, prob in results:
            clean_text = text.strip().upper()
            confidence = round(float(prob), 4)

            # Filtering: Minimum 30% OCR confidence
            if confidence >= 0.30 and len(clean_text) > 1:
                extracted.append({
                    "text": clean_text,
                    "confidence": confidence,
                    "y": int(bbox[0][1]),
                    "x": int(bbox[0][0]),
                })
        return sorted(extracted, key=lambda d: d["y"])

    def _is_valid_name_block(self, text):
        noise = self.identity_keywords + self.validity_keywords + ["BLOOD", "GROUP", "ISSUE", "DATE"]
        if any(n in text for n in noise): return False
        if re.search(r"\d", text): return False # DL names don't contain numbers
        return True

    def _extract_dl_details(self, data_list):
        texts = [d["text"] for d in data_list]
        blob = " ".join(texts)

        extracted = {
            "name": "Not Found",
            "father_name": "Not Found",
            "dob": "Not Found",
            "dl_number": "Not Found",
            "address": "Not Found",
            "pincode": "Not Found",
            "valid_upto": "Not Found"
        }

        # 1. License Number Detection
        dl_match = re.search(self.patterns["dl_no"], blob)
        if dl_match:
            extracted["dl_number"] = dl_match.group()

        # 2. Date of Birth & Pincode
        dob_match = re.search(self.patterns["dob"], blob)
        if dob_match:
            extracted["dob"] = dob_match.group()
        
        pin_match = re.search(self.patterns["pincode"], blob)
        if pin_match:
            extracted["pincode"] = pin_match.group()

        # 3. Validity (Looks for 'Valid Up to' followed by a date)
        validity_match = re.search(r"(VALIDITY|UP TO|UPTO|UNTIL)\s*(\d{2}/\d{2}/\d{4})", blob)
        if validity_match:
            extracted["valid_upto"] = validity_match.group(2)

        # 4. NAME LOGIC
        # Priority: Search for the name right after the License Header keywords
        for i, text in enumerate(texts):
            if any(k in text for k in ["LICENCE", "TRANSPORT", "AUTHORITY"]):
                # Usually name is 1-3 lines down
                for offset in range(1, 4):
                    if i+offset < len(texts) and self._is_valid_name_block(texts[i+offset]):
                        extracted["name"] = texts[i+offset]
                        break
                if extracted["name"] != "Not Found": break

        # 5. FATHER'S NAME LOGIC (Keyword + Up to Comma)
        for i, text in enumerate(texts):
            match = re.search(self.patterns["father_label"], text)
            if match:
                raw_val = text[match.end():].strip()
                if not raw_val and i + 1 < len(texts):
                    raw_val = texts[i + 1]
                # Stop at the first comma (consistent with Aadhaar request)
                extracted["father_name"] = raw_val.split(",")[0].strip()
                break

        # 6. ADDRESS LOGIC (Everything after 'ADDRESS' keyword)
        for i, text in enumerate(texts):
            if "ADDRESS" in text:
                addr_start = text.split("ADDRESS")[-1].strip(": ")
                addr_parts = [addr_start] if addr_start else []
                addr_parts.extend(texts[i + 1:])
                extracted["address"] = ", ".join(addr_parts)
                break

        # Confidence Scoring
        extracted["overall_document_score"] = f"{self._calculate_dl_probability(blob, extracted)}%"

        return extracted

    def process_document(self, images):
        if isinstance(images, str): images = [images]
        
        final_summary = {}
        all_raw_data = []
        highest_score = 0

        for img_path in images:
            raw_data = self._get_ocr_data(img_path)
            parsed = self._extract_dl_details(raw_data)
            
            score_f = float(parsed["overall_document_score"].strip("%"))
            if score_f > highest_score: highest_score = score_f

            all_raw_data.append({"image": img_path, "raw_ocr": raw_data})
            for key, value in parsed.items():
                if value != "Not Found":
                    final_summary[key] = value

        # Ensure defaults
        fields = ["name", "father_name", "dob", "dl_number", "address", "pincode", "valid_upto"]
        for key in fields:
            if key not in final_summary: final_summary[key] = "Not Found"

        final_summary["overall_document_score"] = f"{highest_score}%"

        return json.dumps({
            "status": "success",
            "document_type": "DRIVING_LICENSE",
            "basic_details": final_summary,
            "debug_log": all_raw_data
        }, indent=4)

if __name__ == "__main__":
    scanner = DLScanner()
    # Image of DL Front (often back is not needed unless address is there)
    paths = ["dl.png"] 
    print(scanner.process_document(paths))