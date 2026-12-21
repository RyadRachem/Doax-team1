"""Fictional recruitment with a rubric change between interviews."""


def seed(backend):
    key = "R1"
    backend.publish("hiring_request", key, "Data analyst", "manager")
    backend.review("hiring_request", key, 1, "hr", "Specify reporting tools")
    backend.publish("hiring_request", key, "Data analyst with SQL", "manager", expected=1)
    backend.publish("posting", key, "Data analyst with SQL", "hr")
    backend.review("posting", key, 1, "hr")
    backend.publish("search_strategy", key, "Internal applicants", "manager")
    backend.review("search_strategy", key, 1, "hr")
    backend.publish("rubric", key, {"SQL":{"weight":100,"scale_max":5}}, "hr")
    backend.interview(key, "I1", "A", "hr")
    backend.submit("I1", {"SQL":4}, "assessor")
    backend.publish("rubric", key, {"SQL":{"weight":60,"scale_max":5},
                                    "Reporting":{"weight":40,"scale_max":5}}, "hr", expected=1)
    backend.interview(key, "I2", "B", "hr")
    backend.submit("I2", {"SQL":4,"Reporting":3}, "assessor")
    return key
