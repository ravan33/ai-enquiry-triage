"""Business rules for Tarnwick Climate Services, kept in one place so the
sales team can change them without touching the pipeline code."""

TEAM = {
    "dana": {"name": "Dana Whitlock", "role": "Estimator - air conditioning",
             "email": "dana.whitlock@tarnwick-climate.co.uk"},
    "marek": {"name": "Marek Zielinski", "role": "Estimator - ventilation, heating, design & build",
              "email": "marek.zielinski@tarnwick-climate.co.uk"},
    "jo": {"name": "Jo Parfitt", "role": "Small works coordinator (jobs under £5k)",
           "email": "jo.parfitt@tarnwick-climate.co.uk"},
    "service_desk": {"name": "Service Desk", "role": "Existing customers, servicing & breakdowns",
                     "email": "service@tarnwick-climate.co.uk"},
    "callum": {"name": "Callum Hughes", "role": "Sales Director (escalations, weekly report)",
               "email": "callum.hughes@tarnwick-climate.co.uk"},
}

# Categories the classifier can return
CATEGORIES = [
    "new_enquiry",        # genuine new sales enquiry -> estimator
    "service_request",    # existing customer chasing / breakdown -> service desk
    "tender_alert",       # tender portal alerts -> Callum's weekly digest
    "supplier_marketing", # sales emails from suppliers -> archive
    "job_applicant",      # CVs / applications -> office team
    "other",              # anything unclear -> human review queue
]

SMALL_WORKS_THRESHOLD_GBP = 5000

# Service levels Callum asked for
ACK_SLA_MINUTES = 60            # customer acknowledged within the hour
ESTIMATOR_FIRST_CONTACT_HOURS = 24  # assumption: estimator calls within 1 working day

# Below this confidence a human checks the decision before anything is sent
CONFIDENCE_REVIEW_THRESHOLD = 0.7

# The details estimators say are usually missing up front
QUOTE_INFO_FIELDS = {
    "site_address": "The site address (including postcode)",
    "premises_type": "What type of premises it is (office, retail, school, industrial, etc.)",
    "current_installation": "What is installed at the moment, if anything",
    "photos": "A few photos of the area and any existing equipment",
    "timescale": "When you would like the work done",
    "site_visit": "Whether a site visit is possible, and any access times",
}
