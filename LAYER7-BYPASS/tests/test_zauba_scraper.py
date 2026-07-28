import unittest

from zauba_scraper import extract_open_charges_from_html, is_challenge_page


class ZaubaScraperTests(unittest.TestCase):
    def test_detects_recaptcha_challenge(self):
        html = "<html><body><title>Just a moment</title><div>one more step</div></body></html>"
        self.assertTrue(is_challenge_page(html))

    def test_extracts_open_charge_rows(self):
        html = """
        <html>
          <body>
            <h1>Company Details</h1>
            <table>
              <tr><th>CIN</th><td>U12345MH2020PTC123456</td></tr>
            </table>
            <table>
              <tr>
                <th>Charge ID</th>
                <th>Creation Date</th>
                <th>Modification Date</th>
                <th>Closure Date</th>
                <th>Assets Under Charge</th>
                <th>Amount</th>
                <th>Charge Holder</th>
              </tr>
              <tr>
                <td>CH-100</td>
                <td>01-01-2024</td>
                <td>02-01-2024</td>
                <td>-</td>
                <td>100000</td>
                <td>50000</td>
                <td>Bank</td>
              </tr>
            </table>
          </body>
        </html>
        """

        records = extract_open_charges_from_html(html, company_name="Demo Company")

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["Charge ID"], "CH-100")
        self.assertEqual(records[0]["CIN"], "U12345MH2020PTC123456")
        self.assertEqual(records[0]["Charge Closure Date"], "-")


if __name__ == "__main__":
    unittest.main()
